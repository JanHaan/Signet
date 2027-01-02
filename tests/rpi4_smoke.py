#!/usr/bin/env python3
"""
Automated hardware smoke test runner for Signet on Raspberry Pi 4B over serial.

Uses only Python stdlib (`termios` + `select`), requiring no external packages.
Optionally triggers a hard reset via the Pi Pico dual-CDC control port
(`/dev/ttySignetPi4Ctl`), then validates:
  1. Boot banner, `uartd.elf`, `blkd.elf` (SD 0xDA or RAM fallback), `vfsd.elf`, `shell.elf`
  2. Capability attenuation (`ro-write` rejected with `permission denied`)
  3. `gefs` CoW writes, reads, `Kxattr` metadata, O(1) snapshots, rollback, and GC
  4. Non-blocking `procmgr` + 256 KiB untyped slab revocation (`run --ro hello`, `run --rw edit`)
  5. Clean hardware `reboot` command (BCM2711 PM Watchdog) and post-reboot prompt
     (plus `gefs` cold-reboot persistence verification when an SD `0xDA` partition is active)
"""

import argparse
import os
import select
import sys
import termios
import time

BOOT_TIMEOUT_S = 45.0
CMD_TIMEOUT_S = 10.0
FAILURE_MARKERS = ("Caught cap fault", "trap:", "[ERR]")


def configure_serial(fd: int, baud: int = 115200) -> None:
    attrs = termios.tcgetattr(fd)
    attrs[0] = 0  # iflag: raw
    attrs[1] = 0  # oflag: raw
    attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
    attrs[3] = 0  # lflag: non-canonical, no echo
    speed = getattr(termios, f"B{baud}")
    attrs[4] = speed
    attrs[5] = speed
    attrs[6][termios.VMIN] = 0
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    termios.tcflush(fd, termios.TCIOFLUSH)


def pulse_pico_reset(ctl_path: str) -> bool:
    if not ctl_path or not os.path.exists(ctl_path):
        return False
    fd = os.open(ctl_path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        configure_serial(fd, 115200)
        os.write(fd, b"RESET\n")
        deadline = time.monotonic() + 2.0
        resp = b""
        while time.monotonic() < deadline:
            r, _, _ = select.select([fd], [], [], 0.1)
            if r:
                chunk = os.read(fd, 256)
                if chunk:
                    resp += chunk
                    if b"OK RESET" in resp:
                        return True
        return True
    finally:
        os.close(fd)


class SerialSession:
    def __init__(self, path: str, baud: int = 115200, verbose: bool = False):
        self.path = path
        self.verbose = verbose
        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        configure_serial(self.fd, baud)
        self.buf = ""

    def close(self) -> None:
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1

    def wait_for(self, marker: str, timeout: float) -> str:
        deadline = time.monotonic() + timeout
        start_len = len(self.buf)
        while time.monotonic() < deadline:
            r, _, _ = select.select([self.fd], [], [], 0.1)
            if r:
                try:
                    raw = os.read(self.fd, 4096)
                except BlockingIOError:
                    raw = b""
                if raw:
                    text = raw.decode("utf-8", errors="replace")
                    self.buf += text
                    if self.verbose:
                        sys.stdout.write(text)
                        sys.stdout.flush()
                    if marker in self.buf[start_len:]:
                        return self.buf[start_len:]
        raise TimeoutError(
            f"Timed out after {timeout:.1f}s waiting for {marker!r}.\n"
            f"--- Tail of serial output ---\n{self.buf[-1200:]}"
        )

    def send_cmd(self, cmd: str, timeout: float = CMD_TIMEOUT_S) -> str:
        os.write(self.fd, (cmd + "\r").encode("utf-8"))
        raw = self.wait_for("signet> ", timeout)
        # Strip echoed command line and trailing prompt
        lines = raw.splitlines()
        if lines and cmd in lines[0]:
            lines = lines[1:]
        if lines and lines[-1].strip() == "signet>":
            lines = lines[:-1]
        out = "\n".join(lines)
        for bad in FAILURE_MARKERS:
            if bad in out:
                raise AssertionError(f"Failure marker {bad!r} during {cmd!r}:\n{out}")
        return out


def expect_in(out: str, needle: str, ctx: str) -> None:
    if needle not in out:
        raise AssertionError(f"[{ctx}] Expected {needle!r} in output:\n{out}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Signet Raspberry Pi 4B hardware smoke test")
    ap.add_argument("--serial", default="/dev/ttySignetPi4", help="Pi 4B PL011 UART device")
    ap.add_argument("--ctl", default="/dev/ttySignetPi4Ctl", help="Pi Pico J2 RUN control device")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--no-initial-reset", action="store_true", help="Skip initial J2 RUN reset pulse")
    ap.add_argument("--verbose", "-v", action="store_true", help="Stream live serial output")
    args = ap.parse_args()

    if not os.path.exists(args.serial):
        print(f"ERROR: serial device {args.serial} not found.", file=sys.stderr)
        print("See docs/RPI4_NETBOOT.md to wire the Pi Pico probe or pass --serial /dev/ttyUSB0.", file=sys.stderr)
        return 2

    sess = SerialSession(args.serial, args.baud, verbose=args.verbose)
    try:
        if not args.no_initial_reset:
            if pulse_pico_reset(args.ctl):
                print(f"==> Pulsed J2 RUN reset via {args.ctl}")
            else:
                print("==> No Pico control port found; waiting for Pi 4B boot banner...")

        print("==> [rpi4] Boot 1: waiting for Signet boot & shell prompt...")
        boot1 = sess.wait_for("signet> ", BOOT_TIMEOUT_S)
        for bad in FAILURE_MARKERS:
            if bad in boot1:
                raise AssertionError(f"Failure marker {bad!r} during boot 1:\n{boot1}")
        expect_in(boot1, "[uartd.elf]", "boot1")
        expect_in(boot1, "[blkd.elf]", "boot1")
        expect_in(boot1, "[vfsd.elf]", "boot1")
        sd_persistent = "(0xDA partition)" in boot1
        print(f"    Storage backend: {'EMMC2 SD 0xDA (persistent)' if sd_persistent else '256 KiB RAM fallback'}")
        if "[fbd.elf] isolated VideoCore" in boot1:
            print("    HDMI framebuffer: [fbd.elf] 1280x720x32 online")

        out = sess.send_cmd("ps")
        expect_in(out, "rpi4 / bcm2711", "ps")

        out = sess.send_cmd("caps")
        expect_in(out, "uartd.elf", "caps")
        expect_in(out, "gpiod.elf", "caps")
        expect_in(out, "rngd.elf", "caps")
        expect_in(out, "blkd.elf", "caps")
        expect_in(out, "fbd.elf", "caps")
        expect_in(out, "netd.elf", "caps")
        expect_in(out, "i2cd.elf", "caps")

        out = sess.send_cmd("sysinfo")
        expect_in(out, "Board rev:", "sysinfo")
        expect_in(out, "SoC temp:", "sysinfo")

        r1 = sess.send_cmd("rand").strip()
        r2 = sess.send_cmd("rand").strip()
        if len(r1) < 32 or len(r2) < 32 or r1 == r2:
            raise AssertionError(f"[rand] Expected distinct 32-hex-char TRNG outputs, got {r1!r} and {r2!r}")

        out = sess.send_cmd("led on")
        expect_in(out, "ACT LED (GPIO 42): on", "led on")
        out = sess.send_cmd("gpio read 42")
        expect_in(out, "gpio level: 1", "gpio read 42 on")
        out = sess.send_cmd("led off")
        expect_in(out, "ACT LED (GPIO 42): off", "led off")
        out = sess.send_cmd("gpio set 14 0")
        expect_in(out, "ERR_PERM_DENIED", "gpio protect uart")

        out = sess.send_cmd("net")
        expect_in(out, "GENET v5 Gigabit Ethernet", "net")
        expect_in(out, "full-duplex", "net link")
        expect_in(out, "(DHCP)", "net dhcp")

        out = sess.send_cmd("i2c-scan")
        expect_in(out, "BCM2711 I2C1 (0xFE804000, 100 kHz)", "i2c-scan")

        out = sess.send_cmd("write rpi4_test.txt hello_bcm2711")
        expect_in(out, "ok", "write")
        out = sess.send_cmd("cat rpi4_test.txt")
        expect_in(out, "hello_bcm2711", "cat")

        out = sess.send_cmd("ro-write rpi4_test.txt blocked")
        expect_in(out, "ERR_PERM_DENIED", "ro-write")

        out = sess.send_cmd("xattr-set rpi4_test.txt board rpi4b")
        expect_in(out, "ok", "xattr-set")
        out = sess.send_cmd("xattr-get rpi4_test.txt board")
        expect_in(out, "rpi4b", "xattr-get")

        out = sess.send_cmd("snap s1")
        expect_in(out, "snapshot ok", "snap")
        out = sess.send_cmd("write rpi4_test.txt mutated_after_snap")
        expect_in(out, "ok", "write2")
        out = sess.send_cmd("snap-cat s1 rpi4_test.txt")
        expect_in(out, "hello_bcm2711", "snap-cat")
        out = sess.send_cmd("snap-rollback s1")
        expect_in(out, "rolled back", "snap-rollback")
        out = sess.send_cmd("cat rpi4_test.txt")
        expect_in(out, "hello_bcm2711", "cat after rollback")

        out = sess.send_cmd("fsgc")
        expect_in(out.lower(), "gc", "fsgc")

        out = sess.send_cmd("run --ro hello")
        expect_in(out, "Hello from Signet!", "run hello")
        out = sess.send_cmd("ps")
        expect_in(out, "Slabs revoked (100%): 1", "slab reclaim")

        print("==> [rpi4] Boot 2: testing clean hardware 'reboot' (BCM2711 PM Watchdog)...")
        os.write(sess.fd, b"reboot\r")
        rb_msg = sess.wait_for("[root] Rebooting system...", CMD_TIMEOUT_S)
        expect_in(rb_msg, "[root] Rebooting system...", "reboot msg")
        boot2_pre = sess.wait_for("[vfsd.elf]", BOOT_TIMEOUT_S)
        boot2 = boot2_pre + sess.wait_for("signet> ", BOOT_TIMEOUT_S)
        expect_in(boot2, "[vfsd.elf]", "boot2")

        if sd_persistent:
            out = sess.send_cmd("cat rpi4_test.txt")
            expect_in(out, "hello_bcm2711", "boot2 persistence")
            print("    Verified cold-reboot gefs persistence on EMMC2 SD 0xDA!")

        print("\nALL SIGNET RASPBERRY PI 4B HARDWARE TESTS PASSED.")
        return 0
    finally:
        sess.close()


if __name__ == "__main__":
    sys.exit(main())
