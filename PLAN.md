# Landin-OS Plan

A capability-native, self-hosting `aarch64` operating system written in pure freestanding Landin atop **raw seL4** (targeting QEMU `aarch64` `virt`).

## Architecture

```
┌────────────────────────────────────────────────────────────────────┐
│  Userland Apps (pure Landin, sandboxed with attenuated caps)       │
│  [Shell]   [Editor]   [refine compiler]   [Inspector / cap-top]    │
├────────────────────────────────────────────────────────────────────┤
│  Core OS Services (isolated seL4 processes, IPC-first)             │
│  [Root Task / Proc & Cap Manager]  [Cap-VFS]  [Console / TTY]      │
│  [virtio-blk Driver]  [virtio-console / PL011]  [virtio-gpu (later)]│
├────────────────────────────────────────────────────────────────────┤
│  seL4 Microkernel (aarch64, QEMU virt)                             │
└────────────────────────────────────────────────────────────────────┘
```

## Phase 0: Toolchain & "Hello, seL4" in Pure Landin
*Goal: Boot raw seL4 on QEMU `aarch64` (`virt`) into a pure Landin root task that prints over serial.*

1. **Reproducible Dev Environment**: Set up `flake.nix` / build scripts bundling QEMU (`qemu-system-aarch64`), seL4 kernel build tools (`cmake`, `ninja`, `aarch64` cross-toolchain), and `refine`.
2. **Freestanding `arm64` Landin Target**: Configure `refine` to emit a freestanding `aarch64` ELF for the seL4 root task (custom linker script, `_start` receiving `seL4_BootInfo*` in `x0`, minimal stack/BSS init).
3. **Pure-Landin `sel4` Bindings**: Write minimal `svc #0` syscall wrappers (`seL4_Call`, `seL4_Send`, `seL4_Recv`, `seL4_ReplyRecv`, `seL4_DebugPutChar` / IPC buffer access via `tpidr_el0` / `tpidrro_el0`) in Landin using inline assembly and error atoms.
4. **Milestone Demo**: Boot seL4 in QEMU and print `Landin-OS: root task alive` with a dump of `seL4_BootInfo` (available untyped memory regions, CNode size, boot caps).

## Phase 1: The Capability-Native Root Task
*Goal: Turn raw seL4 boot resources into a dynamic, multi-process Landin microkernel OS.*

1. **Untyped & CSpace Allocators**: Landin-idiomatic allocators backed by seL4 untyped memory (retyping into Frames, PageTables, CNodes, TCBs, Endpoints, Notifications) and a CSlot allocator.
2. **VSpace & ELF Loader**: Map 4 KB pages into fresh `aarch64` VSpaces and load ELF binaries embedded in an initrd/cpio archive.
3. **Dynamic Process Spawner (`procmgr`)**: Spawn isolated Landin child processes with custom, attenuated CSpaces (no ambient authority).
4. **Typed IPC Layer**: Landin IPC protocol (concepts + message registers / shared-memory ring buffers) for synchronous RPC and async notifications.
5. **Milestone Demo**: Root task dynamically spawns two isolated Landin processes (`ping` and `pong`) communicating over a minted seL4 Endpoint, plus a `cap-inspect` demo.

## Phase 2: Isolated Drivers & Capability-Scoped VFS
*Goal: Real I/O with zero drivers in the kernel or root task.*

1. **IRQ & MMIO Delegation**: Root task delegates MMIO frame caps and IRQ handler caps to isolated driver processes.
2. **Console Service (`uartd` / `virtio-console`)**: Isolated serial driver exposing a capability-gated read/write stream endpoint.
3. **Capability-Scoped VFS (`vfsd`)**:
   - Every directory and file handle is a badged seL4 Endpoint capability.
   - No global `/` namespace by default; processes only receive explicit directory capabilities.
   - Start with in-memory `tmpfs` from `initrd`, then add `virtio-blk` + persistent filesystem.
4. **Milestone Demo**: Interactive **Landin Shell** over serial to list/read/write files, inspect processes & capability tables, and spawn sandboxed commands with explicit directory grants.

## Phase 3: The Self-Hosting Workstation
*Goal: Edit and compile Landin code inside Landin-OS.*

1. **Landin `hosted/sel4` Runtime**: Implement Landin's `hosted` I/O, filesystem, and process-spawning interfaces atop Landin-OS capability IPC.
2. **Terminal Editor**: Crisp terminal editor in Landin running over the console service.
3. **Self-Hosting `refine`**: Cross-compile `refine` for Landin-OS, run it in a sandboxed process, and compile + execute a new Landin binary on Landin-OS itself.
4. **Milestone Demo**: Boot Landin-OS -> edit a `.ldn` file -> compile it with `refine` -> run the new binary as a fresh isolated seL4 process.

## Phase 4: Graphical Upgrade (`virtio-gpu`) & Polish
*Goal: Graduate from serial console to a graphical capability-native workstation.*

1. **`virtio-gpu` & `virtio-input` Drivers**: Isolated driver processes owning GPU framebuffer and keyboard/mouse events.
2. **Compositor & Framebuffer Terminal**: Minimal tiling compositor where each window is a shared-memory framebuffer capability.
3. **Live Capability Visualizer**: Side-by-side view of running processes, IPC channels, and granted capabilities.
