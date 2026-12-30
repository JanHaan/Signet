# Landin Compiler & Toolchain Feedback from Landin-OS

Notes on Landin / `refine` ergonomics and missing capabilities encountered while building Landin-OS atop raw seL4 (`aarch64`).

## 1. Freestanding `arm64` target for `refine build`
- **Current state:** `refine targets` supports `linux-arm64` (hosted Linux, links with `_landin_start`), and firmware targets (`cortex-m0`, `rv32`, `xtensa`) that accept `--linker-script` and `--firmware-entry`, but there is no freestanding `arm64` (e.g. `arm64-freestanding` / `aarch64-none`) target.
- **Workaround:** We currently invoke `refine compile --target=linux-arm64 --emit=asm` and link freestanding with `gcc -nostdlib -nostartfiles -static -Wl,-e,_sel4_start -T src/root/linker.ld`.
- **Desired:** A freestanding `arm64` target in `refine` that works with `landin.package` + `refine build` (`--linker-script`, custom entry symbol, no hosted runtime).
