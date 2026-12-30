# Landin Compiler & Toolchain Feedback from Landin-OS

Notes on Landin / `refine` ergonomics and missing capabilities encountered while building Landin-OS atop raw seL4 (`aarch64`).

## 1. Freestanding `arm64` target for `refine build`
- **Current state:** `refine targets` supports `linux-arm64` (hosted Linux, links with `_landin_start`), and firmware targets (`cortex-m0`, `rv32`, `xtensa`) that accept `--linker-script` and `--firmware-entry`, but there is no freestanding `arm64` (e.g. `arm64-freestanding` / `aarch64-none`) target.
- **Workaround:** We currently invoke `refine compile --target=linux-arm64 --emit=asm` and link freestanding with `gcc -nostdlib -nostartfiles -static -Wl,-e,_sel4_start -T src/root/linker.ld`.
- **Desired:** A freestanding `arm64` target in `refine` that works with `landin.package` + `refine build` (`--linker-script`, custom entry symbol, no hosted runtime).

## 2. `link(section: ..., align: ..., keep)` on freestanding `arm64`
- **Current state:** `link(section: ".signet.caps", align: 8, keep)` fails with `L0347` on `linux-arm64` because section placement is currently restricted to firmware targets.
- **Workaround:** Place the `.signet.caps` manifest in a small companion Landin file (`hello_caps.ldn`) and route its `.rodata` into `.signet.caps` (`PT_SIGNET_CAPS`) via `user.ld`.
- **Desired:** Once freestanding `arm64` exists (or for any freestanding build), allow `link(section: ..., align: ..., keep)` so `.signet.caps` manifests can live directly inside each app's main `.ldn` file.

## 3. ELF support in the Landin standard library
- **Current state:** Signet's ELF64 loader (`spawn_elf_manifest`) manually decodes ELF64 header fields, program headers (`PT_LOAD`, `PT_SIGNET_CAPS`), and byte offsets with raw `read_u16`/`read_u32`/`read_u64`.
- **Desired:** First-class ELF (ELF64/ELF32) parsing/inspection support in Landin's standard library (headers, program headers, sections, custom OS-specific segments like `.signet.caps`, usable in both hosted and freestanding builds).


