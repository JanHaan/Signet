# Signet Architecture

**Signet** is a capability-native, self-hosting `aarch64` and `x86_64` operating system written in **100% pure freestanding Landin** (zero C runtime, zero `.S` assembly files) atop the **seL4** microkernel.

---

## 1. Core Design Principles

1. **Zero Ambient Authority:** Every process — including hardware drivers, filesystems, and the shell — starts with an empty CSpace except for the exact capabilities minted by its parent.
2. **Uniform `.signet.caps` Manifests:** Every executable is a static ELF64 binary carrying a `PT_SIGNET_CAPS` (`0x6553474E`) segment declaring its required capabilities. At launch, `procmgr` mints strictly the intersection `(manifest request) ∩ (caller policy & held caps)`.
3. **Minimal Arch-Independent TCB (`src/root/main.ldn` + `lib/rootcore/rootcore.ldn`):** One unified 59-line root task runs on every architecture. It delegates hardware/board bootstrap to `arch/<arch>/board/board.ldn`, unpacks the **USTAR `tar` initrd**, boots isolated drivers and services using `.signet.caps`, carves **reusable 256 KiB per-process untyped slabs**, and runs a unified non-blocking `procmgr` event loop serving `OP_SPAWN`, `OP_WAIT` (deferred via `CNodeSaveCaller`), `OP_PS`, and live dynamic `/proc/caps` (`OP_CAPS`). When a child exits or faults, a single `CNodeRevoke` on its untyped slab reclaims **100% of its physical RAM** (`CNode`, `VSpace`, `PageTable`s, `TCB`, ELF frames, IPC buffer, and 16 KiB stack). Zero drivers, filesystems, or shell logic live in `root`.
4. **Two-Plane Hybrid I/O:**
   - **Control Plane (Fuchsia/9P-inspired synchronous RPC):** `seL4_Call` over badged Endpoints speaking the Signet Capability Protocol (`WALK`, `OPEN`, `READ`, `WRITE`, `STAT`, `LIST`, `CREATE`, `CLOSE`, plus `gefs` extensions `SETXATTR`, `GETXATTR`, `SNAP`, `SNAP_LS`, `SNAP_READ`, `SNAP_ROLLBACK`, `GC`, `REMOVE`, `SRING_KICK`). All endpoints use least-privilege rights (`Write|GrantReply = 9` for clients, `Read = 2` for servers, `Write = 1` for completion senders).
   - **Data Plane (`sring` — `io_uring` / seL4 `sDDF` / WinNT IOCP-inspired):** Lock-free shared-memory Submission/Completion Queue rings (`lib/sring/sring.ldn`) paired with `seL4_Notification` doorbells and bound hardware IRQs (`seL4_TCB_BindNotification`, e.g. PL011 GIC IRQ 33 on `aarch64` and COM1 IOAPIC IRQ 4 on `x86_64`) for 0% idle CPU and 4× batched VirtIO I/O.
5. **Strict Hardware Isolation & Trust Boundaries:** All userland ELFs reject `PF_W|PF_X` segments at load time, map `.text` read-only, zero all fresh frames, isolate faults via badged `fault_ep`, and enforce per-client badged rights (`vfs_ep`, `ninep_ep`, and `blk_ep` `sring` kick right `0x10` granted exclusively to `vfsd.elf`). On **`aarch64`**, hardware **W^X** is enforced via `ExecuteNever` (`PXN`/`UXN`) on all data/stack/IPC/MMIO pages plus `ARMPageUnify_Instruction` on `.text`. On **`x86_64`**, `.text` is read-only and each PCI/ISA driver receives an attenuated `seL4_X86_IOPort` capability restricted to its probed I/O port window (`0x3F8..0x3FF` or PCI BAR0); note that upstream seL4's `x86_64` `makeUserPTE` currently hardcodes `xd = 0`, so hardware NX on `x86_64` data pages awaits kernel-side NX support. *Hardware platform note:* QEMU `virt` (`aarch64`) packs 8 VirtIO-MMIO slots per 4 KiB page and QEMU runs without an SMMU/IOMMU, so DMA-capable drivers share the DMA trust domain under QEMU.
6. **Three-Tier Storage Stack (Full Parity Across `aarch64` & `x86_64`):**
   - **Boot `initrd`:** Standard **USTAR `tar`** archive embedded in the boot image (`uartd.elf`, `blkd.elf`, `ninepd.elf`, `vfsd.elf`, `shell.elf`, `edit.elf`, `hello.elf`).
   - **Host Share (`/host`):** Isolated **`virtio-9p`** driver (`src/drivers/virtio_mmio_9p` on `aarch64`, `src/drivers/virtio_pci_9p` on `x86_64`) speaking Plan 9 `9P2000.L` with badged RO/RW enforcement (`host-ls`, `host-cat`, bidirectional `cp`).
   - **Persistent Disk (`/`):** **`gefs`-style CoW B-tree** running in arch-independent `vfsd.elf` atop `blkd.elf` (`virtio_mmio_blk` on `aarch64`, `virtio_pci_blk` on `x86_64`, both over shared-memory `sring` + 4× VirtIO multi-descriptor batching + hardware IRQ) — alternating A/B atomic superblocks (magic `"GEFSSGN3"`, sectors `0`/`1`), 64-bit FNV-1a checksums covering superblocks, 8 KiB CoW tree roots, and 1 KiB `Kdat` extents, `VIRTIO_BLK_T_FLUSH` commit barriers, transactional in-RAM rollback on failure, and staged mark-and-sweep dead-block GC (`fsgc`) protecting active, snapshot, and alternate A/B recovery generations.

---

## 2. System Topology

```mermaid
flowchart TB
    subgraph L3["Userland Plane (Arch-Independent ELF64 VSpaces + .signet.caps)"]
        SHELL["shell.elf (Interactive CLI & Policy Launcher)"]
        EDIT["edit.elf (Terminal Editor)"]
        REFINE["refine.elf (Phase 3 Self-Hosting Compiler)"]
    end

    subgraph L2["Service Plane (Arch-Independent ELF64 Services)"]
        VFSD["vfsd.elf (gefs CoW B-tree + Kxattr + Ksnap + GC)"]
        COMP["compositor.elf (Phase 4 Tiling WM)"]
    end

    subgraph L1["Driver Plane (Isolated Hardware Drivers: QEMU MMIO/PCI + RPi 4B BCM2711)"]
        UARTD["uartd.elf (PL011 IRQ 33/153 / COM1 IOAPIC IRQ 4)"]
        BLKD["blkd.elf (VirtIO-MMIO / VirtIO-PCI / BCM2711 EMMC2 SDHCI)"]
        NINEPD["ninepd.elf (VirtIO-MMIO / VirtIO-PCI 9P2000.L /host)"]
        NETD["netd.elf (BCM2711 GENET v5 GbE + IRQ 189: ARP/ICMP/DHCP/UDP/TFTP/HTTP)"]
        RPI_HW["gpiod.elf + rngd.elf + i2cd.elf + fbd.elf (BCM2711 GPIO/TRNG/I2C/Mailbox)"]
    end

    subgraph L0["Trusted Core"]
        ROOT["src/root/main.ldn + lib/rootcore + arch/board"]
        SEL4["seL4 Microkernel (aarch64 / x86_64 MMU, CSpaces, IPC, IRQs)"]
    end

    SHELL -->|"SPAWN/WAIT/PS/CAPS + policy"| ROOT
    SHELL -->|"8-op IPC"| VFSD
    SHELL -->|"8-op IPC"| NINEPD
    SHELL -->|"8-op IPC"| UARTD
    EDIT -->|"attenuated VFS cap"| VFSD
    EDIT -->|"CONSOLE cap"| UARTD
    REFINE -->|"RO /src, RW /out"| VFSD

    VFSD -->|"12 KiB sring VMO + kick"| BLKD
    NETD -->|"RO VFS + procmgr + sysinfo + rng"| VFSD

    ROOT -.->|"MMIO/IOPort + IRQ"| UARTD
    ROOT -.->|"MMIO/PCI + DMA + IRQ"| BLKD
    ROOT -.->|"MMIO/PCI + DMA + IRQ"| NINEPD
    ROOT -.->|"GENET MMIO + 64K DMA + IRQ 189"| NETD
    ROOT -.->|"Ascending BCM2711 MMIO"| RPI_HW
    ROOT -.->|"VSpace + .signet.caps CSpace"| L2
    ROOT -.->|"VSpace + .signet.caps CSpace"| L3

    L1 --> SEL4
    L2 --> SEL4
    L3 --> SEL4
    ROOT --> SEL4
```

---

## 3. Policy-Attenuated Spawn & Reclamation Flow

```mermaid
sequenceDiagram
    participant Shell as shell.elf
    participant Proc as root / procmgr
    participant VFS as vfsd.elf
    participant App as edit.elf (Fresh VSpace)

    Shell->>Proc: OP_SPAWN(app_id=edit, policy=VFS:RO)
    Proc->>Proc: Lookup "edit.elf" in USTAR tar initrd
    Proc->>Proc: Allocate all objects from 256 KiB per-process untyped slab
    Proc->>Proc: Enforce W^X + icache unify, intersect VFS(RW & RO) = RO (badge=1)
    Proc->>Proc: Record job in live proc table and resume TCB
    Proc-->>Shell: reply(OK, job_id) [non-blocking]
    Shell->>Proc: OP_WAIT(job_id) [or continue immediately if background &]
    App->>VFS: OP_READ("README.txt") [kernel stamps badge=1]
    VFS-->>App: OK + FNV-1a verified bytes
    App->>VFS: OP_WRITE("README.txt", ...) [kernel stamps badge=1]
    VFS-->>App: ERR_PERM_DENIED
    App->>Proc: DONE notification (badge = 0x1000 | job_id)
    Proc->>Proc: reap_proc(job_id): CNodeRevoke(slab) reclaims 100% RAM + recycles CSlots
    Proc-->>Shell: OP_WAIT reply(OK)
```

---

## 4. `gefs`-Style CoW B-Tree + `Kxattr` + Dead-Block GC Storage Model

Every persistent filesystem state in `vfsd.elf` lives in a **CoW B-tree** backed by alternating A/B atomic superblocks (sectors `0` & `1`, magic `"GEFSSGN3"`, 64-bit FNV-1a checksums covering superblocks, 8 KiB tree roots, and 1 KiB `Kdat` extents, plus `VIRTIO_BLK_T_FLUSH` barriers) and a **staged mark-and-sweep live-block bitmap allocator** that protects the active tree, the alternate valid A/B recovery generation, and all immutable `Ksnap` snapshots:

| Key Tag | Key | Value | Status & Purpose |
| :--- | :--- | :--- | :--- |
| `Kent` (`1`) | `(parent_qid, name)` | `(qid, size, kind)` | Implemented — hierarchical file/directory entry |
| `Kdat` (`2`) | `(file_qid, blk_idx)` | `(pblk, fnv1a_hash)` | Implemented — checksummed 1 KiB CoW data extents (multi-block files up to 8 KiB) |
| `Kxattr` (`3`) | `(file_qid, attr_name)` | Inline `val[<=48 B]` | Implemented — Signet extended attributes (`xattr-set`, `xattr-get`) |
| `Ksnap` (`4`) | `(snap_name)` | `(root_blk, gen)` | Implemented — O(1) CoW snapshot (`snap`, `snap-ls`, `snap-cat`, `snap-rollback`) |
| `Kup` (`5`) | `(dir_qid)` | `(parent_qid, name)` | Implemented — parent directory back-pointer (`..` traversal & `mkdir`) |

---

## 5. Multi-Arch & Multi-Board Repository Layout (Zero `.S` Files)

Adding a new target (e.g. `riscv64`) or board (e.g. `rpi5`) only requires an `arch/<arch>/board/<board>/board.ldn`; all drivers are organized by hardware device and all services/apps/rootcore are 100% arch- and board-independent.

```text
Signet/
├── arch/
│   ├── aarch64/
│   │   ├── sel4/sel4.ldn             # Pure-Landin aarch64 seL4 ABI, SMC/PSCI & paging
│   │   ├── crt0/crt0.ldn             # Pure-Landin naked `_start` trampoline
│   │   └── board/
│   │       ├── qemu-arm-virt/        # PL011 + VirtIO-MMIO + DMA + PSCI reboot
│   │       └── rpi4/                 # BCM2711 ascending MMIO, 7 isolated drivers + PM WDOG reboot
│   └── x86_64/
│       ├── sel4/sel4.ldn             # Pure-Landin x86_64 seL4 ABI, naked syscall, IOAPIC, IOPort
│       ├── crt0/crt0.ldn             # Pure-Landin naked `_start` trampoline
│       └── board/pc99/               # COM1 IOAPIC IRQ 4 + PCI scan + 16K DMA + 8042/CF9 reboot
├── lib/
│   ├── rootcore/rootcore.ldn         # Shared W^X ELF64 loader, 256 KiB slabs, boot_vfsd, procmgr
│   ├── ipc/ipc.ldn                   # Capability protocol opcodes, .signet.caps ABI & console helpers
│   ├── tar/tar.ldn                   # Pure-Landin USTAR tar initrd parser
│   └── sring/sring.ldn               # Lock-free shared-memory ring buffer primitives
├── src/
│   ├── root/main.ldn                 # Single arch-independent root task for all targets
│   ├── drivers/
│   │   ├── pl011/                    # ARM PL011 UART (IRQ 33 on virt / IRQ 153 on BCM2711)
│   │   ├── uart16550/                # PC COM1 16550 UART (IOAPIC IRQ 4)
│   │   ├── virtio_mmio_blk/          # VirtIO-MMIO v2 block + sring + IRQ
│   │   ├── virtio_pci_blk/           # VirtIO-PCI block + sring + IOAPIC IRQ
│   │   ├── virtio_mmio_9p/           # VirtIO-MMIO v2 9P2000.L (/host)
│   │   ├── virtio_pci_9p/            # VirtIO-PCI 9P2000.L (/host)
│   │   ├── sdhci_bcm2711/            # BCM2711 EMMC2 SDHCI 3.0 (0xDA partition + RAM fallback)
│   │   ├── genet_bcm2711/            # BCM2711 GENET v5 GbE (IRQ 189: ARP/ICMP/DHCP/UDP/TFTP/HTTP)
│   │   ├── rng200_bcm2711/           # BCM2711 RNG200 hardware TRNG
│   │   ├── gpio_bcm2711/             # BCM2711 GPIO & ACT-LED (UART pins 14/15 protected)
│   │   ├── i2c_bcm2711/              # BCM2711 BSC1 I2C1 bus (100 kHz)
│   │   └── rpi_fb/                   # BCM2711 VideoCore Mailbox (1280x720x32 HDMI + telemetry)
│   ├── services/
│   │   └── vfsd/                     # Arch-independent gefs CoW B-tree + Kxattr + Ksnap + GC
│   └── apps/
│       ├── shell.ldn                 # Interactive shell (bg jobs, caps, gefs, net, gpio, i2c, reboot)
│       ├── edit.ldn                  # Arch-independent terminal editor
│       └── hello.ldn                 # Arch-independent minimal test app
├── tools/
│   ├── rpi4_rig.py                   # Remote/local NetBoot + Pi Pico flock-safe rig runner
│   └── pico_probe/                   # RP2040 dual-CDC UART + open-drain J2 RUN reset firmware
├── tests/
│   ├── qemu_smoke.py                 # Automated 5-boot QEMU test suite (aarch64, x86_64, cross-arch)
│   └── rpi4_smoke.py                 # Automated 2-boot real Raspberry Pi 4B hardware smoke suite
├── docs/
│   ├── ARCHITECTURE.md               # System design, Mermaid diagrams & storage model
│   ├── SYSCALLS.md                   # 8-op IPC, sring, and .signet.caps spec
│   ├── RPI4_BOOT.md                  # Raspberry Pi 4B SD card & serial bring-up guide
│   ├── RPI4_NETBOOT.md               # Raspberry Pi 4B TFTP NetBoot + Pi Pico rig guide
│   └── BCM2711_OPEN_VPU.md           # Research roadmap for open VideoCore VI start4.elf
├── LANDIN_FEEDBACK.md                # Compiler/toolchain ergonomics notes for Landin/refine
└── third_party/                      # seL4, seL4_tools, util_libs
```
