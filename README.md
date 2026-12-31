# Signet

**Signet** is a capability-native, self-hosting `aarch64` and `x86_64` operating system written in pure freestanding **Landin** atop the **seL4** microkernel.

Every driver, filesystem, and userland application runs in its own hardware-isolated seL4 VSpace (with hardware **W^X** on `aarch64`, and ELF-level W^X + read-only `.text` on `x86_64`), an attenuated CSpace minted exclusively from its declarative ELF64 `.signet.caps` (`PT_SIGNET_CAPS = 0x6553474E`) manifest, and zero ambient authority.

---

## Highlights

- **Pure Freestanding Landin on Raw seL4 (`aarch64` & `x86_64`, zero `.S` files):** Hand-written pure-Landin seL4 syscall/ABI bindings ([arch/aarch64/sel4/sel4.ldn](arch/aarch64/sel4/sel4.ldn), [arch/x86_64/sel4/sel4.ldn](arch/x86_64/sel4/sel4.ldn)), naked `_start` / `_sel4_start` stubs, arch-independent `src/root/main.ldn` + [lib/rootcore/rootcore.ldn](lib/rootcore/rootcore.ldn), and zero C runtime.
- **Minimal TCB & Per-Process Untyped Slabs ([src/root/main.ldn](src/root/main.ldn), [lib/rootcore/rootcore.ldn](lib/rootcore/rootcore.ldn)):** One unified arch-independent `root` / `procmgr` unpacks a USTAR `tar` initrd, delegates hardware setup to `arch/<arch>/board/board.ldn`, boots isolated services, and serves non-blocking `OP_SPAWN`, `OP_WAIT` (`CNodeSaveCaller`), `OP_PS`, and live dynamic `/proc/caps` (`OP_CAPS`). Dynamic processes allocate all kernel objects from reusable **256 KiB untyped slabs** for 100% physical RAM reclamation via a single `CNodeRevoke`.
- **Isolated Hardware Drivers & Services (standalone W^X ELF64 binaries, organized by hardware device):**
  - `src/drivers/pl011` (`aarch64`) / `src/drivers/uart16550` (`x86_64`) — IRQ-driven serial console (`uartd.elf`) on GIC IRQ 33 / IOAPIC IRQ 4 with bound seL4 `Notification` (0% idle CPU).
  - `src/drivers/virtio_mmio_blk` (`aarch64`) / `src/drivers/virtio_pci_blk` (`x86_64`) — IRQ-driven VirtIO block driver (`blkd.elf`) with DMA, 4× multi-descriptor batching, and shared-memory `sring` VMO.
  - `src/drivers/virtio_mmio_9p` (`aarch64`) / `src/drivers/virtio_pci_9p` (`x86_64`) — VirtIO Plan 9 `9P2000.L` driver (`ninepd.elf`) mounting a live host directory at `/host`.
  - `src/services/vfsd` (arch-independent) — **`gefs`-style CoW B-tree** persistent filesystem atop `blkd.elf` + `sring`: alternating A/B atomic superblocks, 64-bit FNV-1a checksums, multi-block `Kdat` extents, hierarchical `Kup` directories, `Kxattr` extended attributes, O(1) `Ksnap` snapshots (`snap`, `snap-ls`, `snap-cat`, `snap-rollback`), and mark-and-sweep dead-block GC (`fsgc`).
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

# 2. Configure, build, and boot in QEMU (defaults to host architecture)
nix develop --command make run

# 3. Or explicitly select a target architecture (`aarch64` or `x86_64`)
nix develop --command make ARCH=aarch64 run
nix develop --command make ARCH=x86_64 run

# 4. Run the automated QEMU end-to-end test suite for both architectures
nix develop --command make test

# 5. Build a bootable Raspberry Pi 4B image (`build/aarch64-rpi4/kernel8.img`)
nix develop --command make ARCH=aarch64 BOARD=rpi4 build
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
- [docs/RPI4_BOOT.md](docs/RPI4_BOOT.md) — Raspberry Pi 4B (`bcm2711`) `kernel8.img` SD card & serial console bring-up guide.
- [PLAN.md](PLAN.md) — Roadmap toward self-hosting Landin compilation and a capability-native graphical workstation.
- [LANDIN_FEEDBACK.md](LANDIN_FEEDBACK.md) — Compiler and toolchain ergonomics notes fed back into Landin.

---

## License

Dual-licensed under either of:

- **Apache License, Version 2.0** ([LICENSE-APACHE](LICENSE-APACHE))
- **MIT License** ([LICENSE-MIT](LICENSE-MIT))

at your option.
