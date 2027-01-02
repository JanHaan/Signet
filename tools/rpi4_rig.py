#!/usr/bin/env python3
"""
Fast, safe iteration runner for Signet on Raspberry Pi 4B hardware.

Supports both:
  - Local mode (when running directly on the host with TFTP + Pi Pico probe)
  - Remote rig mode (configured via .rpi4-rig.env, environment variables, or
    CLI flags --tftp-host / --probe-host over SSH)

All probe operations take an exclusive flock on the probe host so concurrent
commands never collide on /dev/ttySignetPi4 or /dev/ttySignetPi4Ctl.

Examples:
  tools/rpi4_rig.py ping
  tools/rpi4_rig.py deploy
  tools/rpi4_rig.py boot --deploy --timeout 35
  tools/rpi4_rig.py reset
  tools/rpi4_rig.py cmd "ps"
  tools/rpi4_rig.py console
  tools/rpi4_rig.py smoke --deploy -v
"""

import argparse
import os
import shlex
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_IMAGE = REPO_ROOT / "build/aarch64-rpi4/kernel8.img"
DEFAULT_SMOKE = REPO_ROOT / "tests/rpi4_smoke.py"
DEFAULT_ENV_FILE = REPO_ROOT / ".rpi4-rig.env"


def load_rig_env() -> dict[str, str]:
    """Load optional gitignored .rpi4-rig.env (KEY=VALUE, comments with #)."""
    vals: dict[str, str] = {}
    if DEFAULT_ENV_FILE.is_file():
        for raw in DEFAULT_ENV_FILE.read_text().splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k:
                vals[k] = v
    return vals


def rig_setting(env_file: dict[str, str], key: str, default: str) -> str:
    return os.environ.get(key, env_file.get(key, default))


def run_probe_python(probe_host: str, script: str, script_args: list[str], stream: bool = True) -> int:
    """Execute a stdlib-only Python snippet on the probe host (local or SSH) under flock."""
    cmd = [
        "flock",
        "/tmp/signet-rpi4-rig.lock",
        "python3",
        "-u",
        "-",
        *script_args,
    ]
    if probe_host:
        full_cmd = ["ssh", "-o", "BatchMode=yes", probe_host, shlex.join(cmd)]
    else:
        full_cmd = cmd
    proc = subprocess.run(
        full_cmd,
        input=script.encode("utf-8"),
        stdout=None if stream else subprocess.PIPE,
        stderr=None if stream else subprocess.PIPE,
    )
    return proc.returncode


PROBE_CTL_SCRIPT = r"""
import os, select, sys, termios, time

ctl_path, action = sys.argv[1], sys.argv[2].upper()
if not os.path.exists(ctl_path):
    print(f"ERROR: control device {ctl_path} not found.", file=sys.stderr)
    sys.exit(2)

fd = os.open(ctl_path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
try:
    a = termios.tcgetattr(fd)
    a[0] = 0; a[1] = 0; a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[3] = 0
    a[4] = termios.B115200; a[5] = termios.B115200
    a[6][termios.VMIN] = 0; a[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, a)
    termios.tcflush(fd, termios.TCIOFLUSH)

    os.write(fd, (action + "\n").encode("ascii"))
    deadline = time.monotonic() + 2.0
    resp = b""
    while time.monotonic() < deadline:
        r, _, _ = select.select([fd], [], [], 0.1)
        if r:
            chunk = os.read(fd, 256)
            if chunk:
                resp += chunk
                if b"\n" in resp:
                    break
    text = resp.decode("utf-8", errors="replace").strip()
    if not text:
        print(f"ERROR: no reply to {action} from {ctl_path}", file=sys.stderr)
        sys.exit(1)
    print(text)
finally:
    os.close(fd)
"""

PROBE_BOOT_SCRIPT = r"""
import os, select, sys, termios, time

serial_path = sys.argv[1]
ctl_path = sys.argv[2]
timeout_s = float(sys.argv[3])
until_marker = sys.argv[4]
do_reset = sys.argv[5] == "1"

for label, path in (("serial", serial_path), ("control", ctl_path)):
    if (label == "serial" or do_reset) and not os.path.exists(path):
        print(f"ERROR: {label} device {path} not found.", file=sys.stderr)
        sys.exit(2)

def cfg(fd):
    a = termios.tcgetattr(fd)
    a[0] = 0; a[1] = 0; a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[3] = 0
    a[4] = termios.B115200; a[5] = termios.B115200
    a[6][termios.VMIN] = 0; a[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, a)
    termios.tcflush(fd, termios.TCIOFLUSH)

uart = os.open(serial_path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
cfg(uart)
try:
    if do_reset:
        ctl = os.open(ctl_path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            cfg(ctl)
            os.write(ctl, b"RESET\n")
            dl = time.monotonic() + 2.0
            resp = b""
            while time.monotonic() < dl:
                r, _, _ = select.select([ctl], [], [], 0.1)
                if r:
                    resp += os.read(ctl, 256)
                    if b"\n" in resp:
                        break
            sys.stderr.write(f"==> [{ctl_path}] {resp.decode('utf-8', 'replace').strip()}\n")
            sys.stderr.flush()
        finally:
            os.close(ctl)

    deadline = time.monotonic() + timeout_s
    buf = ""
    found = False
    while time.monotonic() < deadline:
        r, _, _ = select.select([uart], [], [], 0.2)
        if r:
            try:
                chunk = os.read(uart, 4096)
            except BlockingIOError:
                chunk = b""
            if chunk:
                text = chunk.decode("utf-8", errors="replace")
                sys.stdout.write(text)
                sys.stdout.flush()
                buf += text
                if until_marker and until_marker in buf:
                    found = True
                    break
    if until_marker and not found:
        sys.stderr.write(f"\n==> Timed out after {timeout_s:.1f}s waiting for {until_marker!r}\n")
        sys.exit(124)
finally:
    os.close(uart)
"""

PROBE_CMD_SCRIPT = r"""
import os, select, sys, termios, time

serial_path, cmd_str, timeout_s = sys.argv[1], sys.argv[2], float(sys.argv[3])
if not os.path.exists(serial_path):
    print(f"ERROR: serial device {serial_path} not found.", file=sys.stderr)
    sys.exit(2)

fd = os.open(serial_path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
try:
    a = termios.tcgetattr(fd)
    a[0] = 0; a[1] = 0; a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[3] = 0
    a[4] = termios.B115200; a[5] = termios.B115200
    a[6][termios.VMIN] = 0; a[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, a)
    termios.tcflush(fd, termios.TCIOFLUSH)

    os.write(fd, (cmd_str + "\r").encode("utf-8"))
    deadline = time.monotonic() + timeout_s
    buf = ""
    while time.monotonic() < deadline:
        r, _, _ = select.select([fd], [], [], 0.1)
        if r:
            chunk = os.read(fd, 4096)
            if chunk:
                text = chunk.decode("utf-8", errors="replace")
                sys.stdout.write(text)
                sys.stdout.flush()
                buf += text
                if "signet> " in buf:
                    sys.exit(0)
    sys.stderr.write(f"\n==> Timed out after {timeout_s:.1f}s waiting for 'signet> '\n")
    sys.exit(124)
finally:
    os.close(fd)
"""

PROBE_CONSOLE_SCRIPT = r"""
import os, select, sys, termios, tty

serial_path = sys.argv[1]
if not os.path.exists(serial_path):
    print(f"ERROR: serial device {serial_path} not found.", file=sys.stderr)
    sys.exit(2)

uart = os.open(serial_path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
a = termios.tcgetattr(uart)
a[0] = 0; a[1] = 0; a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL; a[3] = 0
a[4] = termios.B115200; a[5] = termios.B115200
a[6][termios.VMIN] = 0; a[6][termios.VTIME] = 0
termios.tcsetattr(uart, termios.TCSANOW, a)

stdin_fd = sys.stdin.fileno()
old_tty = termios.tcgetattr(stdin_fd)
sys.stderr.write(f"==> Connected to {serial_path} (115200 8N1). Press Ctrl-] to exit.\r\n")
sys.stderr.flush()
try:
    tty.setraw(stdin_fd)
    while True:
        r, _, _ = select.select([stdin_fd, uart], [], [], 0.5)
        if stdin_fd in r:
            data = os.read(stdin_fd, 256)
            if not data or b"\x1d" in data:
                break
            os.write(uart, data)
        if uart in r:
            data = os.read(uart, 4096)
            if data:
                os.write(sys.stdout.fileno(), data)
finally:
    termios.tcsetattr(stdin_fd, termios.TCSADRAIN, old_tty)
    os.close(uart)
    sys.stderr.write("\n==> Disconnected.\n")
"""


def do_deploy(image: Path, tftp_host: str, tftp_dir: str) -> None:
    if not image.is_file():
        print(f"ERROR: image not found: {image}", file=sys.stderr)
        print("Build it first with: nix develop --command make ARCH=aarch64 BOARD=rpi4 build", file=sys.stderr)
        sys.exit(2)

    tmp_path = f"{tftp_dir}/kernel8.img.tmp"
    dst_path = f"{tftp_dir}/kernel8.img"

    if tftp_host:
        subprocess.run(["scp", "-q", str(image), f"{tftp_host}:{tmp_path}"], check=True)
        subprocess.run(
            [
                "ssh",
                "-o",
                "BatchMode=yes",
                tftp_host,
                f"chmod 0644 {shlex.quote(tmp_path)} && mv -f {shlex.quote(tmp_path)} {shlex.quote(dst_path)}",
            ],
            check=True,
        )
        print(f"==> Deployed {image} -> {tftp_host}:{dst_path} ({image.stat().st_size} bytes)")
    else:
        os.makedirs(tftp_dir, exist_ok=True)
        subprocess.run(["cp", str(image), tmp_path], check=True)
        os.chmod(tmp_path, 0o644)
        os.replace(tmp_path, dst_path)
        print(f"==> Deployed {image} -> {dst_path} ({image.stat().st_size} bytes)")


def main() -> int:
    rig_env = load_rig_env()
    ap = argparse.ArgumentParser(description="Signet Raspberry Pi 4B hardware rig runner")
    ap.add_argument("--tftp-host", default=rig_setting(rig_env, "RPI4_TFTP_HOST", ""), help="SSH host for TFTP dir (empty = local)")
    ap.add_argument("--tftp-dir", default=rig_setting(rig_env, "RPI4_TFTP_DIR", "/srv/tftp/signet-pi4"))
    ap.add_argument("--probe-host", default=rig_setting(rig_env, "RPI4_PROBE_HOST", ""), help="SSH host with Pi Pico probe (empty = local)")
    ap.add_argument("--serial", default=rig_setting(rig_env, "RPI4_SERIAL", "/dev/ttySignetPi4"))
    ap.add_argument("--ctl", default=rig_setting(rig_env, "RPI4_CTL", "/dev/ttySignetPi4Ctl"))
    ap.add_argument("--image", type=Path, default=DEFAULT_IMAGE)

    sub = ap.add_subparsers(dest="subcmd", required=True)

    for action in ("ping", "reset", "hold", "release"):
        sub.add_parser(action, help=f"Send {action.upper()} to Pi Pico control port")

    sub.add_parser("deploy", help="Atomically stage kernel8.img to the TFTP directory")

    p_boot = sub.add_parser("boot", help="Capture UART boot output (with optional deploy + RESET)")
    p_boot.add_argument("--deploy", action="store_true", help="Deploy kernel8.img before resetting")
    p_boot.add_argument("--no-reset", action="store_true", help="Listen without pulsing RESET")
    p_boot.add_argument("--timeout", type=float, default=35.0)
    p_boot.add_argument("--until", default="signet> ", help="Stop early once marker appears (empty = wait full timeout)")

    p_cmd = sub.add_parser("cmd", help="Run a single Signet shell command over UART")
    p_cmd.add_argument("command", help="Shell command string")
    p_cmd.add_argument("--timeout", type=float, default=10.0)

    sub.add_parser("console", help="Interactive 115200 8N1 serial console (Ctrl-] to exit)")

    p_smoke = sub.add_parser("smoke", help="Run tests/rpi4_smoke.py against the Pi 4B")
    p_smoke.add_argument("--deploy", action="store_true", help="Deploy kernel8.img before running smoke test")
    p_smoke.add_argument("--no-initial-reset", action="store_true")
    p_smoke.add_argument("-v", "--verbose", action="store_true")

    args = ap.parse_args()

    if args.subcmd in ("ping", "reset", "hold", "release"):
        return run_probe_python(args.probe_host, PROBE_CTL_SCRIPT, [args.ctl, args.subcmd])

    if args.subcmd == "deploy":
        do_deploy(args.image, args.tftp_host, args.tftp_dir)
        return 0

    if args.subcmd == "boot":
        if args.deploy:
            do_deploy(args.image, args.tftp_host, args.tftp_dir)
        return run_probe_python(
            args.probe_host,
            PROBE_BOOT_SCRIPT,
            [args.serial, args.ctl, str(args.timeout), args.until, "0" if args.no_reset else "1"],
        )

    if args.subcmd == "cmd":
        return run_probe_python(args.probe_host, PROBE_CMD_SCRIPT, [args.serial, args.command, str(args.timeout)])

    if args.subcmd == "console":
        cmd = ["flock", "/tmp/signet-rpi4-rig.lock", "python3", "-u", "-c", PROBE_CONSOLE_SCRIPT, args.serial]
        if args.probe_host:
            return subprocess.run(["ssh", "-t", args.probe_host, shlex.join(cmd)]).returncode
        return subprocess.run(cmd).returncode

    if args.subcmd == "smoke":
        if args.deploy:
            do_deploy(args.image, args.tftp_host, args.tftp_dir)
        smoke_args = ["--serial", args.serial, "--ctl", args.ctl]
        if args.no_initial_reset:
            smoke_args.append("--no-initial-reset")
        if args.verbose:
            smoke_args.append("--verbose")
        return run_probe_python(args.probe_host, DEFAULT_SMOKE.read_text(), smoke_args)

    return 2


if __name__ == "__main__":
    sys.exit(main())
