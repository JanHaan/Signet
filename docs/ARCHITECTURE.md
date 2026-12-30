# Signet Architecture

**Signet** is a capability-native, self-hosting `aarch64` operating system written in pure freestanding **Landin** atop the **seL4** microkernel.

---

## 1. Core Design Principles

1. **Zero Ambient Authority:** Every process — including hardware drivers, filesystems, and the shell — starts with an empty CSpace except for the exact capabilities minted by its parent.
2. **Uniform `.signet.caps` Manifests:** Every executable is a static ELF64 binary carrying a `PT_SIGNET_CAPS` (`0x6553474E`) segment declaring its required capabilities. At launch, `procmgr` mints strictly the intersection `(manifest request) ∩ (caller policy & held caps)`.
3. **Minimal TCB (`root` / `procmgr`):** The root task owns physical memory (`Untyped`), `ASIDPool`, `IRQControl`, and the root `CNode`. It unpacks the **USTAR `tar` initrd**, boots isolated drivers and services using `.signet.caps`, carves **reusable 256 KiB per-process untyped slabs**, and runs a unified non-blocking event loop serving `OP_SPAWN`, `OP_WAIT` (deferred via `CNodeSaveCaller`), `OP_PS`, and live dynamic `/proc/caps` (`OP_CAPS`). When a child exits or faults, a single `CNodeRevoke` on its untyped slab reclaims **100% of its physical RAM** (`CNode`, `VSpace`, `PageTable`s, `TCB`, ELF frames, IPC buffer, and 16 KiB stack). Zero drivers, filesystems, or shell logic live in `root`.
4. **Two-Plane Hybrid I/O:**
   - **Control Plane (Fuchsia/9P-inspired synchronous RPC):** `seL4_Call` over badged Endpoints speaking the Signet Capability Protocol (`WALK`, `OPEN`, `READ`, `WRITE`, `STAT`, `LIST`, `CREATE`, `CLOSE`, plus `gefs` extensions `SETXATTR`, `GETXATTR`, `SNAP`, `SNAP_LS`, `SNAP_READ`, `SNAP_ROLLBACK`, `GC`). All endpoints use least-privilege rights (`Write|GrantReply = 9` for clients, `Read = 2` for servers, `Write = 1` for completion senders).
   - **Data Plane (`sring` — `io_uring` / seL4 `sDDF` / WinNT IOCP-inspired):** Lock-free shared-memory Submission/Completion Queue rings (`lib/sring/sring.ldn`) paired with `seL4_Notification` doorbells and bound hardware IRQs (`seL4_TCB_BindNotification`, e.g. PL011 IRQ 33 in `uartd.elf`) for zero-CPU idle and batched I/O.
5. **Strict Hardware Isolation & Trust Boundaries:** All userland ELFs enforce **W^X** (`PT_LOAD` segment permissions mapped with `ExecuteNever` on data/stacks/IPC/MMIO and `ARMPageUnify_Instruction` on `.text`), zeroed frames, badged `fault_ep` isolation, and per-client badged rights (`vfs_ep`, `ninep_ep`, and `blk_ep` `sring` kick right `0x10` granted exclusively to `vfsd.elf`). *Hardware platform note:* QEMU `virt` packs 8 VirtIO-MMIO slots per 4 KiB page and runs without an SMMU/IOMMU, so `blkd.elf` and `ninepd.elf` share the VirtIO-MMIO window and DMA trust domain on QEMU `virt`.
6. **Three-Tier Storage Stack:**
   - **Boot `initrd`:** Standard **USTAR `tar`** archive embedded in the boot image (`uartd.elf`, `blkd.elf`, `ninepd.elf`, `vfsd.elf`, `shell.elf`, `edit.elf`, `hello.elf`).
   - **Host Share (`/host`):** Isolated IRQ-driven **`virtio-9p`** driver (`ninepd.elf`) speaking Plan 9 9P2000.L over VirtIO-MMIO v2 with badged RO/RW enforcement (`host-ls`, `host-cat`, bidirectional `cp`).
   - **Persistent Disk (`/`):** **`gefs`-style CoW B-tree** running in `vfsd.elf` atop `blkd.elf` (`virtio-blk` over shared-memory `sring` + 4x VirtIO multi-descriptor batching + SPI IRQ) — alternating A/B atomic superblocks (magic `"GEFSSGN2"`, sectors `0`/`1`), 64-bit FNV-1a checksums covering superblocks, 8 KiB CoW tree roots, and 1 KiB `Kdat` extents, `VIRTIO_BLK_T_FLUSH` commit barriers, transactional in-RAM rollback on failure, and mark-and-sweep dead-block GC (`fsgc`) protecting active, snapshot, and alternate A/B recovery generations.

---

## 2. System Topology

```mermaid
flowchart TB
    subgraph L3["Userland Plane (Isolated ELF64 VSpaces + .signet.caps CSpaces)"]
        SHELL["shell.elf (Interactive CLI & Policy Launcher)"]
        EDIT["edit.elf (Terminal Editor)"]
        REFINE["refine.elf (Phase 3 Self-Hosting Compiler)"]
    end

    subgraph L2["Service Plane (Isolated ELF64 Services)"]
        VFSD["vfsd.elf (gefs-style CoW B-tree + Kxattr + Badged RO/RW)"]
        NINEPD["9pd.elf (virtio-9p Host Mount /host)"]
        COMP["compositor.elf (Phase 4 Tiling WM)"]
    end

    subgraph L1["Driver Plane (Isolated MMIO + DMA + Bound IRQ Drivers)"]
        UARTD["uartd.elf (PL011 0x09000000 + IRQ 33)"]
        BLKD["blkd.elf (virtio-blk 0x0A000000 + DMA + IRQ)"]
        GPUD["gpud.elf (Phase 4 virtio-gpu + virtio-input)"]
    end

    subgraph L0["Trusted Core"]
        ROOT["root / procmgr (USTAR tar Loader, ELF64 + .signet.caps, Reap & Live /proc)"]
        SEL4["seL4 Microkernel (aarch64 MMU, CSpaces, IPC, Notifications, IRQs)"]
    end

    SHELL -->|"SPAWN/WAIT/PS + policy (--ro/--rw)"| ROOT
    SHELL -->|"8-op IPC + sring"| VFSD
    SHELL -->|"8-op IPC + sring"| NINEPD
    SHELL -->|"8-op IPC + sring"| UARTD
    EDIT -->|"attenuated VFS cap"| VFSD
    EDIT -->|"CONSOLE cap"| UARTD
    REFINE -->|"RO /src, RW /out"| VFSD

    VFSD -->|"sring SQ/CQ + DMA VMO"| BLKD
    COMP -->|"Shared Framebuffer VMOs"| GPUD

    ROOT -.->|"PL011 MMIO + IRQ"| UARTD
    ROOT -.->|"VirtIO MMIO + DMA + IRQ"| BLKD
    ROOT -.->|"VirtIO-9P MMIO + DMA"| NINEPD
    ROOT -.->|"GPU MMIO + DMA"| GPUD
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
    Proc->>Proc: Enforce W^X + ARMPageUnify_Instruction, intersect VFS(RW & RO) = RO (badge=1)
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

Every persistent filesystem state in `vfsd.elf` lives in a **CoW B-tree** backed by alternating A/B atomic superblocks (sectors `0` & `1`, magic `"GEFSSGN2"`, 64-bit FNV-1a checksums covering superblocks, 8 KiB tree roots, and 1 KiB `Kdat` extents, plus `VIRTIO_BLK_T_FLUSH` barriers) and a **mark-and-sweep live-block bitmap allocator** that protects the active tree, the alternate valid A/B recovery generation, and all immutable `Ksnap` snapshots:

| Key Tag | Key | Value | Status & Purpose |
| :--- | :--- | :--- | :--- |
| `Kent` (`1`) | `(parent_qid, name)` | `(qid, size, kind)` | Implemented — hierarchical file/directory entry |
| `Kdat` (`2`) | `(file_qid, blk_idx)` | `(pblk, fnv1a_hash)` | Implemented — checksummed 1 KiB CoW data extents (multi-block files up to 8 KiB) |
| `Kxattr` (`3`) | `(file_qid, attr_name)` | Inline `val[<=48 B]` | Implemented — Signet extended attributes (`xattr-set`, `xattr-get`) |
| `Ksnap` (`4`) | `(snap_name)` | `(root_blk, gen)` | Implemented — O(1) CoW snapshot (`snap`, `snap-ls`, `snap-cat`, `snap-rollback`) |
| `Kup` (`5`) | `(dir_qid)` | `(parent_qid, name)` | Implemented — parent directory back-pointer (`..` traversal & `mkdir`) |

---

## 5. Modular Repository Layout

```text
Signet/
├── docs/
│   ├── ARCHITECTURE.md      # System design, Mermaid diagrams & storage model
│   └── SYSCALLS.md          # 8-op IPC, sring, and .signet.caps spec
├── lib/
│   ├── sel4/sel4.ldn        # Pure-Landin aarch64 seL4 syscalls & object wrappers
│   ├── ipc/ipc.ldn          # Capability protocol opcodes, .signet.caps ABI & console helpers
│   ├── tar/tar.ldn          # Pure-Landin USTAR tar initrd parser
│   └── sring/sring.ldn      # Lock-free shared-memory ring buffer primitives
├── src/
│   ├── root/main.ldn        # Minimal TCB: boot, USTAR/ELF64 W^X loader, slabs & non-blocking procmgr
│   ├── drivers/
│   │   ├── uartd/           # Isolated PL011 IRQ-33 + sring driver ELF + .signet.caps
│   │   ├── blkd/            # Isolated virtio-blk MMIO v2 + DMA driver ELF + .signet.caps
│   │   └── ninepd/          # Isolated virtio-9p (9P2000.L /host) driver ELF + .signet.caps
│   ├── services/
│   │   └── vfsd/            # Isolated gefs CoW B-tree + Kxattr + Ksnap + GC ELF + .signet.caps
│   └── apps/
│       ├── shell.ldn        # Isolated interactive shell (bg jobs, caps, gefs, host) + .signet.caps
│       ├── edit.ldn         # Isolated terminal editor + .signet.caps
│       └── hello.ldn        # Minimal test app + .signet.caps
├── LANDIN_FEEDBACK.md       # Compiler/toolchain ergonomics notes for Landin/refine
└── third_party/             # seL4, seL4_tools, util_libs
```
