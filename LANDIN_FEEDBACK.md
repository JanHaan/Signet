# Landin Compiler & Toolchain Feedback from Signet

Notes on Landin / `refine` ergonomics and missing capabilities encountered while building **Signet** atop raw seL4 (`aarch64` & `x86_64`). Tracked in Landin's `ROADMAP.md` under **R42** (`roadmap/inputs/signet-feedback.md`).

## 1. Freestanding `arm64` target for `refine build` *(Landin R42.10 — planned)*
- **Current state:** `refine targets` supports `linux-arm64` (hosted Linux, links with `_landin_start`), and firmware targets (`cortex-m0`, `rv32`, `xtensa`) that accept `--linker-script` and `--firmware-entry`, but there is no freestanding `arm64` (e.g. `arm64-freestanding` / `aarch64-none`) target.
- **Workaround:** We currently invoke `refine compile --target=linux-arm64 --emit=asm` and link freestanding with `gcc -nostdlib -nostartfiles -static -Wl,-e,_sel4_start -T src/root/linker.ld`.
- **Desired:** A freestanding `arm64` target in `refine` that works with `landin.package` + `refine build` (`--linker-script`, custom entry symbol, no hosted runtime).

## 2. `link(section: ..., align: ..., keep)` on freestanding `arm64` *(Landin R42.10 — planned)*
- **Current state:** `link(section: ".signet.caps", align: 8, keep)` fails with `L0347` on `linux-arm64` because section placement is currently restricted to firmware targets.
- **Workaround:** Place the `.signet.caps` manifest in a small companion Landin file (`hello_caps.ldn`) and route its `.rodata` into `.signet.caps` (`PT_SIGNET_CAPS`) via `user.ld`.
- **Desired:** Once freestanding `arm64` exists (or for any freestanding build), allow `link(section: ..., align: ..., keep)` so `.signet.caps` manifests can live directly inside each app's main `.ldn` file.

## 3. ELF support in the Landin standard library *(Landin R42.20 — planned)*
- **Current state:** Signet's ELF64 loader (`load_elf_manifest`) manually decodes ELF64 header fields, program headers (`PT_LOAD`, `PT_SIGNET_CAPS`), and byte offsets with raw `read_u16`/`read_u32`/`read_u64`.
- **Desired:** First-class ELF (ELF64/ELF32) parsing/inspection support in Landin's standard library (headers, program headers, sections, custom OS-specific segments like `.signet.caps`, usable in both hosted and freestanding builds).

## 4. Explicit wrapping integer arithmetic for hashes & checksums *(Resolved — native `+%`, `-%`, `*%`)*
- **Resolution:** Landin already provides native wrapping operators (`+%`, `-%`, `*%`, documented in `tour.md` `[0300]`). Signet has replaced its inline-assembly `mul_wrap` helper and modular wraparound workarounds with `*%` (FNV-1a in `vfsd.ldn`) and `-%` (ring indices in `sring.ldn` and VirtIO `blkd.ldn`). Landin routed discoverability to its R32 documentation pass.

## 5. `platform/signet` target & `hosted` stdlib support *(Landin R42.40 — planned)*
- **Current state:** `refine` targets hosted Linux/macOS (`linux-arm64`, etc.) or bare-metal firmware targets, so Signet userland binaries (`shell.elf`, `edit.elf`, `vfsd.elf`, and eventually self-hosted `refine.elf`) cannot use Landin's `hosted` standard library (console I/O, filesystem, process spawning, memory allocation) without compiling against Linux syscalls that don't exist on seL4.
- **Workaround:** Every Signet binary currently implements a custom `_start` naked stub, links `-nostdlib`, and calls Signet's `lib/sel4` + `lib/ipc` directly.
- **Desired:** A first-class `platform/signet` backend in Landin's runtime/stdlib implementing the `hosted` capability surface atop Signet's capability IPC (`OP_READ`/`OP_WRITE`/`OP_LIST`/`OP_STAT`/`OP_SPAWN`/`OP_WAIT`) and `.signet.caps` manifests, enabling unmodified hosted Landin programs — and eventually the `refine` compiler itself — to run natively on Signet.

## 6. `x86_64` inline `assembler.block` ergonomics for `syscall` ABI *(Landin R42.30 — planned)*
- **Current state:** On `x86_64`, seL4's `syscall` instruction clobbers `%rsp` (requiring `movq %rsp, %rbx; syscall; movq %rbx, %rsp`), but ordinary `assembler.block` rejects naming `%rsp` (`L0330`) and forbids `call` (`L0330`), while `extern(naked)` requires a `() -> none` signature (`L0345`).
- **Workaround:** Defined `extern(naked) () -> none` trampolines (`link(symbol: "_sel4_x64_syscall_raw")`) directly inside pure Landin (`arch/x86_64/sel4/sel4.ldn`) and called them via `extern(c) link(symbol: "_sel4_x64_syscall_raw")` — eliminating all `.S` files completely, at the cost of a small extra `call`/`ret` trampoline.
- **Desired:** Allow saving/restoring `%rsp` across `syscall` in ordinary `assembler.block` (or allow `extern(naked)` with typed ABI parameters) so `x86_64` syscalls can be inlined directly like `aarch64` (`svc #0`).


