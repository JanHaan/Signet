#!/usr/bin/env python3
"""Automated QEMU end-to-end test suite for Signet (aarch64 & x86_64)."""

import os
import pty
import select
import subprocess
import sys
import tempfile
import time


def qemu_cmd(arch: str, disk_path: str) -> list[str]:
    if arch == "aarch64":
        return [
            "qemu-system-aarch64",
            "-machine", "virt",
            "-cpu", "cortex-a53",
            "-m", "size=2048",
            "-nographic",
            "-global", "virtio-mmio.force-legacy=false",
            "-drive", f"file={disk_path},if=none,format=raw,id=hd0",
            "-device", "virtio-blk-device,drive=hd0",
            "-virtfs", "local,path=.,mount_tag=host0,security_model=none,id=host0",
            "-device", "virtio-9p-device,fsdev=host0,mount_tag=host0",
            "-kernel", "build/aarch64-qemu-arm-virt/images/landin_root-image-arm-qemu-arm-virt",
        ]
    if arch == "x86_64":
        return [
            "qemu-system-x86_64",
            "-machine", "pc",
            "-cpu", "max",
            "-m", "512",
            "-nographic",
            "-serial", "mon:stdio",
            "-drive", f"file={disk_path},if=none,format=raw,id=hd0",
            "-device", "virtio-blk-pci,drive=hd0",
            "-virtfs", "local,path=.,mount_tag=host0,security_model=none,id=host0",
            "-device", "virtio-9p-pci,fsdev=host0,mount_tag=host0",
            "-kernel", "build/x86_64-pc99/images/kernel-x86_64-pc99",
            "-initrd", "build/x86_64-pc99/images/landin_root-image-x86_64-pc99",
        ]
    raise ValueError(f"Unsupported arch: {arch}")


def strip_echo(cmd: str, raw_out: str) -> str:
    """Strip the echoed command line and trailing 'signet>' prompt."""
    clean = raw_out.replace("\r\n", "\n").replace("\r", "\n")
    idx = clean.find(cmd)
    if idx != -1:
        nl = clean.find("\n", idx + len(cmd))
        clean = clean[nl + 1:] if nl != -1 else ""
    if clean.rstrip().endswith("signet>"):
        clean = clean.rstrip()[:-len("signet>")]
    return clean.strip()


def check_no_kernel_errors(text: str, ctx: str) -> None:
    for bad in ("[ERR]", "Caught cap fault", "trap:"):
        if bad in text:
            raise AssertionError(
                f"[{ctx}] unexpected error marker {bad!r} in output:\n{text[-2000:]}"
            )


def run_boot(
    arch: str, disk_path: str, commands: list[str], verbose: bool = False
) -> tuple[str, list[tuple[str, str]]]:
    master, slave = pty.openpty()
    proc = subprocess.Popen(
        qemu_cmd(arch, disk_path),
        stdin=slave,
        stdout=slave,
        stderr=slave,
        close_fds=True,
    )
    os.close(slave)

    def read_until_prompt(timeout: float = 15.0) -> str:
        buf = b""
        deadline = time.time() + timeout
        while time.time() < deadline:
            r, _, _ = select.select([master], [], [], 0.2)
            if r:
                try:
                    chunk = os.read(master, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                if verbose:
                    sys.stdout.buffer.write(chunk)
                    sys.stdout.buffer.flush()
                buf += chunk
                if b"signet>" in buf:
                    return buf.decode("utf-8", "replace")
        raise TimeoutError(
            f"[{arch}] timed out waiting for 'signet>' prompt.\n"
            f"--- last output ---\n{buf[-2000:].decode('utf-8', 'replace')}"
        )

    try:
        boot_log = read_until_prompt(20.0)
        check_no_kernel_errors(boot_log, f"{arch}/boot")
        results: list[tuple[str, str]] = []
        for cmd in commands:
            os.write(master, (cmd + "\r").encode("utf-8"))
            raw = read_until_prompt(15.0)
            out = strip_echo(cmd, raw)
            check_no_kernel_errors(out, f"{arch}/{cmd}")
            results.append((cmd, out))
        return boot_log, results
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()
        os.close(master)


def assert_in(haystack: str, needle: str, ctx: str) -> None:
    if needle not in haystack:
        raise AssertionError(
            f"[{ctx}] expected {needle!r} in command output.\n--- output ---\n{haystack}"
        )


def test_arch(arch: str, disk_path: str, verbose: bool = False) -> None:
    print(f"==> [{arch}] Boot 1: services, capability attenuation, gefs CoW, snapshots, GC, slabs, 9P /host")
    _, res1 = run_boot(
        arch,
        disk_path,
        [
            "caps",
            "ro-write README.txt forbidden",
            "mkdir docs",
            "write docs/note.txt signet_test_ok",
            "cat docs/note.txt",
            "xattr-set docs/note.txt lang landin",
            "xattr-get docs/note.txt lang",
            "snap v1",
            "write docs/note.txt mutated_v2",
            "snap-cat v1 docs/note.txt",
            "snap-rollback v1",
            "cat docs/note.txt",
            "fsgc",
            "run hello &",
            "wait 1",
            "ps",
            "host-ls",
            "cp /host/Makefile /mk.copy",
            "cat mk.copy",
        ],
        verbose=verbose,
    )
    # Validate every command's own echo-stripped output individually
    for svc in ("uartd.elf", "blkd.elf", "9pd.elf", "vfsd.elf", "shell.elf"):
        assert_in(res1[0][1], svc, f"{arch}/caps")
    assert_in(res1[1][1], "ERR_PERM_DENIED", f"{arch}/ro-write")
    assert_in(res1[4][1], "signet_test_ok", f"{arch}/cat-initial")
    assert_in(res1[6][1], "landin", f"{arch}/xattr-get")
    assert_in(res1[7][1], "snapshot ok", f"{arch}/snap")
    assert_in(res1[9][1], "signet_test_ok", f"{arch}/snap-cat-isolation")
    assert_in(res1[11][1], "signet_test_ok", f"{arch}/cat-after-rollback")
    assert_in(res1[13][1], "Hello from Signet!", f"{arch}/procmgr-bg")
    assert_in(res1[15][1], "Slabs revoked (100%): 1", f"{arch}/slab-revoke")
    assert_in(res1[16][1], "README.md", f"{arch}/host-ls")
    assert_in(res1[18][1], "HOST_ARCH", f"{arch}/cp-host-to-gefs")

    print(f"==> [{arch}] Boot 2: cold-reboot gefs persistence verification")
    _, res2 = run_boot(
        arch,
        disk_path,
        [
            "cat docs/note.txt",
            "xattr-get docs/note.txt lang",
            "snap-ls",
            "cat mk.copy",
        ],
        verbose=verbose,
    )
    assert_in(res2[0][1], "signet_test_ok", f"{arch}/reboot-cat")
    assert_in(res2[1][1], "landin", f"{arch}/reboot-xattr")
    assert_in(res2[2][1], "v1", f"{arch}/reboot-snap")
    assert_in(res2[3][1], "HOST_ARCH", f"{arch}/reboot-multiblock")
    print(f"  [PASS] {arch}")


def test_cross_arch(disk_path: str, verbose: bool = False) -> None:
    print("==> [cross-arch] Mounting aarch64-written gefs disk on x86_64")
    _, res = run_boot(
        "x86_64",
        disk_path,
        [
            "cat docs/note.txt",
            "xattr-get docs/note.txt lang",
            "snap-ls",
            "cat mk.copy",
        ],
        verbose=verbose,
    )
    assert_in(res[0][1], "signet_test_ok", "cross-arch/cat")
    assert_in(res[1][1], "landin", "cross-arch/xattr")
    assert_in(res[2][1], "v1", "cross-arch/snap")
    assert_in(res[3][1], "HOST_ARCH", "cross-arch/multiblock")
    print("  [PASS] cross-arch (aarch64 -> x86_64)")


def main() -> int:
    verbose = "--verbose" in sys.argv or "-v" in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    archs = args if args else ["aarch64", "x86_64"]

    with tempfile.TemporaryDirectory(prefix="signet-test-") as tmpdir:
        disks: dict[str, str] = {}
        for arch in archs:
            disk = os.path.join(tmpdir, f"disk-{arch}.img")
            subprocess.check_call(
                ["dd", "if=/dev/zero", f"of={disk}", "bs=1024", "count=1024", "status=none"]
            )
            disks[arch] = disk
            test_arch(arch, disk, verbose=verbose)

        if "aarch64" in disks and "x86_64" in disks:
            test_cross_arch(disks["aarch64"], verbose=verbose)

    print("\nALL SIGNET QEMU TESTS PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
