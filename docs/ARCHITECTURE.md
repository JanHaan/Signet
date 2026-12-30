# Signet Architecture

**Signet** is a capability-native, self-hosting `aarch64` operating system written in pure freestanding **Landin** atop the **seL4** microkernel.

---

## 1. Core Design Principles

1. **Zero Ambient Authority:** Every process — including hardware drivers, filesystems, and the shell — starts with an empty CSpace except for the exact capabilities minted by its parent.
2. **Uniform `.signet.caps` Manifests:** Every executable is a static ELF64 binary carrying a `PT_SIGNET_CAPS` (`0x6553474E`) segment declaring its required capabilities. At launch, `procmgr` mints strictly the intersection `(manifest request) ∩ (caller policy & held caps)`.
3. **Minimal TCB (`root` / `procmgr`):** The root task owns physical memory (`Untyped`), `ASIDPool`, `IRQControl`, and the root `CNode`. It unpacks the **USTAR `tar` initrd**, boots core drivers and services using `.signet.caps`, and then serves only process/memory management (`SPAWN`, `WAIT`, `REAP`, `PS`, `VMO_ALLOC`). Zero drivers, filesystems, or shell logic live in `root`.
4. **Two-Plane Hybrid I/O:**
   - **Control Plane (Fuchsia/9P-inspired synchronous RPC):** `seL4_Call` over badged Endpoints speaking the 8-op Signet Capability Protocol (`WALK`, `OPEN`, `READ`, `WRITE`, `STAT`, `LIST`, `CREATE`, `CLOSE`).
   - **Data Plane (`sring` — `io_uring` / seL4 `sDDF` / WinNT IOCP-inspired):** Lock-free shared-memory Submission/Completion Queue (SQ/CQ) rings in 4 KiB VMOs paired with `seL4_Notification` doorbells and bound hardware IRQs (`seL4_TCB_BindNotification`) for zero-CPU idle and batched zero-copy I/O.
5. **Fuchsia-Style Flat Client Namespace:** Each process holds a lightweight client-side prefix mount table in `lib/signet` (e.g. `/dev/cons -> slot 1`, `/ -> slot 2`, `/host -> slot 3`, `/proc -> slot 4`) for Plan 9 path ergonomics with zero extra IPC hops.
6. **Three-Tier Storage Stack:**
   - **Boot `initrd`:** Standard **USTAR `tar`** archive embedded in the boot image (`uartd.elf`, `blkd.elf`, `9pd.elf`, `vfsd.elf`, `shell.elf`, `edit.elf`, `hello.elf`).
   - **Host Share (`/host`):** Isolated **`virtio-9p`** driver (`9pd.elf`) speaking Plan 9 9P2000 over VirtIO for frictionless host file sharing in QEMU.
   - **Persistent Disk (`/`):** **`gefs`-style CoW B-tree** running in `vfsd.elf` atop `blkd.elf` (`virtio-blk`) — unified tagged KV store (`Kent`, `Kdat`, `Kup`, `Ksnap`) plus **`Kxattr`** (inline ≤ 256 B / extent-backed > 256 B) for Signet extended attributes, checksummed blocks, and O(1) snapshots.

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

    Shell->>Proc: OP_SPAWN(name="edit.elf", policy=VFS:RO)
    Proc->>Proc: Lookup "edit.elf" in USTAR tar initrd
    Proc->>Proc: Allocate VSpace + ASID, load PT_LOAD segments
    Proc->>Proc: Parse PT_SIGNET_CAPS -> intersect VFS(RW & RO) = RO (badge=1)
    Proc->>Proc: Record PID & caps in live proc table; resume TCB
    Proc-->>Shell: reply(OK, pid)
    Shell->>Proc: OP_WAIT(pid)
    App->>VFS: OP_READ("README.txt") [kernel stamps badge=1]
    VFS-->>App: OK + bytes
    App->>VFS: OP_WRITE("README.txt", ...) [kernel stamps badge=1]
    VFS-->>App: ERR_PERM_DENIED
    App->>Proc: DONE notification
    Proc->>Proc: reap(pid): CNodeRevoke + recycle frames, TCB & CSlots
    Proc-->>Shell: OP_WAIT reply(OK, exit_code)
```

---

## 4. `gefs`-Style CoW B-Tree + `Kxattr` Storage Model

Every persistent filesystem state in `vfsd.elf` lives in a single **CoW B-tree** (starting as a clean CoW B+tree and upgradable to Bε pivot write-buffers without changing the key schema):

| Key Tag | Key | Value | Purpose |
| :--- | :--- | :--- | :--- |
| `Kent` | `(parent_qid, name)` | `Stat` (`qid`, `mode`, `size`, `mtime`, `atime`, `uid`, `gid`) | Directory entry + inline metadata |
| `Kdat` | `(qid, block_offset)` | `BlockPtr(pblk, hash64)` | Checksummed 4 KiB data block pointer |
| `Kup` | `(qid)` | `(parent_qid, name)` | Parent back-pointer for `..` |
| `Kxattr` | `(qid, attr_name)` | `Inline(≤256 B)` or `Extent(attr_qid)` | Signet extended attributes (tags, capability labels, MIME) |
| `Ksnap` | `(snap_id)` | `TreeRoot(pblk, hash64, height)` | O(1) CoW snapshot root |

---

## 5. Modular Repository Layout

```text
Signet/
├── docs/
│   ├── ARCHITECTURE.md      # System design & diagrams
│   └── SYSCALLS.md          # 8-op IPC, sring, and .signet.caps spec
├── lib/
│   ├── sel4/                # Pure-Landin aarch64 seL4 syscalls & object wrappers
│   ├── signet/              # 8-op protocol, console/VFS clients, sring, flat mount table
│   └── elf/                 # Pure-Landin ELF64, PT_SIGNET_CAPS & USTAR tar parsers
├── src/
│   ├── root/                # Minimal init + allocators + tar/ELF loader + procmgr + reap
│   ├── drivers/
│   │   ├── uartd/           # Isolated PL011 driver ELF + .signet.caps
│   │   ├── blkd/            # Isolated virtio-blk driver ELF + .signet.caps
│   │   └── ninepd/          # Isolated virtio-9p driver ELF + .signet.caps
│   ├── services/
│   │   └── vfsd/            # Isolated gefs-style CoW B-tree + Kxattr VFS ELF + .signet.caps
│   └── apps/
│       ├── shell/           # Isolated interactive shell ELF + .signet.caps
│       ├── edit/            # Isolated terminal editor ELF + .signet.caps
│       └── hello/           # Minimal test app ELF + .signet.caps
└── third_party/             # seL4, seL4_tools, util_libs
```
