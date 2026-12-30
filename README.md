# Signet

**Signet** is a capability-native, self-hosting `aarch64` and `x86_64` operating system written in pure freestanding **Landin** atop the **seL4** microkernel.

Every driver, filesystem, and userland application runs in its own hardware-isolated seL4 VSpace with strict **W^X** enforcement, an attenuated CSpace minted exclusively from its declarative ELF64 `.signet.caps` (`PT_SIGNET_CAPS = 0x6553474E`) manifest, and zero ambient authority.

---

## Highlights

- **Pure Freestanding Landin on Raw seL4 (`aarch64` & `x86_64`):** Hand-written seL4 syscall/ABI bindings ([lib/sel4/sel4.ldn](lib/sel4/sel4.ldn), [lib/sel4_x86_64/sel4.ldn](lib/sel4_x86_64/sel4.ldn)), arch-independent userland (`shell.elf`, `edit.elf`, `hello.elf`, `vfsd.elf`), and zero C runtime.
- **Minimal TCB & Per-Process Untyped Slabs ([src/root/main.ldn](src/root/main.ldn)):** `root` / `procmgr` unpacks a USTAR `tar` initrd, boots isolated services, and serves non-blocking `OP_SPAWN`, `OP_WAIT` (`CNodeSaveCaller`), `OP_PS`, and live dynamic `/proc/caps` (`OP_CAPS`). Dynamic processes allocate all kernel objects from reusable **256 KiB untyped slabs** for 100% physical RAM reclamation via a single `CNodeRevoke`.
- **Isolated Drivers & Services (standalone W^X ELF64 binaries):**
  - `uartd.elf` — PL011 UART driver with bound hardware IRQ 33 (`IRQControl_Get` + `TCB_BindNotification`) and lock-free `sring` RX ring.
  - `blkd.elf` — VirtIO-MMIO v2 block driver (`virtio-blk`) with DMA.
  - `ninepd.elf` — VirtIO-MMIO v2 Plan 9 `9P2000.L` driver (`virtio-9p`) mounting a live host directory at `/host`.
  - `vfsd.elf` — **`gefs`-style CoW B-tree** persistent filesystem atop `blkd.elf`: alternating A/B atomic superblocks, 64-bit FNV-1a checksums, multi-block `Kdat` extents, hierarchical `Kup` directories, `Kxattr` extended attributes, O(1) `Ksnap` snapshots (`snap`, `snap-ls`, `snap-cat`, `snap-rollback`), and mark-and-sweep dead-block GC (`fsgc`).
- **Isolated Userland Apps:**
  - `shell.elf` — Interactive shell with policy-attenuated launcher (`run --ro` / `run --rw`), concurrent background jobs (`run ... &`, `wait <job>`), bidirectional `cp` (`/host` ↔ `/`), and `gefs` snapshot/xattr/GC tools.
  - `edit.elf` — Terminal text editor demonstrating capability attenuation (`run --ro edit` vs `run --rw edit`).
  - `hello.elf` — Minimal `.signet.caps` test binary.

---

## Building & Running (QEMU `aarch64` & `x86_64`)

Signet uses a Nix flake (`flake.nix`) providing `cmake`, `ninja`, `aarch64` & `x86_64` cross-toolchains, `qemu-system-aarch64`, `qemu-system-x86_64`, and the Landin compiler (`refine`).

```sh
# 1. Clone seL4 dependencies into third_party/ (if not already present)
#    third_party/seL4, third_party/seL4_tools, third_party/util_libs

# 2. Configure, build, and boot in QEMU (aarch64 — full gefs + virtio-blk + virtio-9p + IRQ stack)
nix develop --command make run

# 3. Configure, build, and boot in QEMU (x86_64 / pc99 — COM1 uartd + slabs + procmgr + shell)
nix develop --command make run-x86_64
```

Inside the Signet shell (`signet>`), type `help` to explore commands:

```text
ls [dir]                    mkdir <dir>                 cp <src> <dst>
cat <file>                  write <f> <txt>             ro-write <f> <txt>
xattr-set <f> <k> <v>       xattr-get <f> <k>           fsstat / fsgc
snap <name>                 snap-ls                     snap-cat <snap> <file>
snap-rollback <snap>        caps / ps                   run [--ro|--rw] <app> [&]
wait <job>                  host-ls / host-cat <file>   blk-read / blk-write
```

---

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — System topology, Mermaid diagrams, `.signet.caps` lifecycle, and `gefs` CoW B-tree storage model.
- [docs/SYSCALLS.md](docs/SYSCALLS.md) — Hybrid Fuchsia + Plan 9 capability IPC protocol specification.
- [PLAN.md](PLAN.md) — Roadmap toward self-hosting Landin compilation and a capability-native graphical workstation.
- [LANDIN_FEEDBACK.md](LANDIN_FEEDBACK.md) — Compiler and toolchain ergonomics notes fed back into Landin.

---

## License

Dual-licensed under either of:

- **Apache License, Version 2.0** ([LICENSE-APACHE](LICENSE-APACHE))
- **MIT License** ([LICENSE-MIT](LICENSE-MIT))

at your option.
