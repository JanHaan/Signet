# Research Note: Building a Minimal Open-Source VPU `start4.elf` for BCM2711

This document outlines how to use the **Raspberry Pi 4B NetBoot + Pi Pico bench** ([`docs/RPI4_NETBOOT.md`](RPI4_NETBOOT.md)) to research and build a minimal, open-source **VideoCore VI (VPU)** `start4.elf` capable of booting Signet's `kernel8.img` on Cortex-A72 — and how to progress from stage-2 (`start4.elf`) all the way to stage-1 (SPI EEPROM) if desired.

---

## 1. Why Replacing `start4.elf` over TFTP Is the Sweet Spot

On BCM2711 (Raspberry Pi 4B), the boot chain runs on the **VideoCore VI VPU** (32-bit scalar + 16-way vector RISC core) before ARM Cortex-A72 cores are released from reset:

```mermaid
flowchart LR
    ROM["1. On-chip Mask ROM\n(immutable)"] --> EEPROM["2. SPI EEPROM (pieeprom.bin)\nLPDDR4 training + GENET + TFTP"]
    EEPROM --> START4["3. start4.elf (VPU ELF)\nClocks, Mailbox, ARM release"]
    START4 --> ARM["4. Cortex-A72 (EL3/EL2/EL1)\nSignet kernel8.img (seL4)"]
```

Because retail Pi 4Bs **do not have secure-boot OTP fuses blown**, the SPI EEPROM will happily load an **unsigned, custom VideoCore ELF** named `start4.elf` from `epycmicro`'s TFTP server.

This gives you two huge advantages for rapid research:
1. **LPDDR4 SDRAM, PMIC rails, PCIe, and Ethernet TFTP are already initialized** by the SPI EEPROM before `start4.elf` enters `_start`. You can focus immediately on VPU programming, clocks, Mailbox, HDMI, and ARM bring-up without writing LPDDR4 PHY training first.
2. **5-second edit → TFTP → `GLOBAL_EN` reset cycle** with zero risk of bricking the board (if your `start4.elf` hangs, you just swap the file on `epycmicro` and pulse `RESET` on `/dev/ttySignetPi4Ctl`).

---

## 2. VideoCore VI ISA & Open-Source Toolchains

The VideoCore VI VPU scalar ISA is backwards-compatible with VideoCore IV (`vc4`) for all boot/control code (32-bit general registers `r0..r31`, 16/32/48-bit variable-length instructions, memory-mapped peripherals at VPU legacy bus `0x7E000000` — same register offsets as ARM `0xFE000000`).

### Existing Open-Source Toolchains & References
- **`vc4-toolchain` (`gcc` + `binutils` for `vc4-elf`):** Mature GCC backend by Julian Brown / Kristina Brooks / cleverca22 (`https://github.com/itszor/vc4-toolchain`). Compiles standard C + inline asm directly to `vc4-elf` ELF32 binaries.
- **`rpi-open-firmware` & `lk-overlay`:** Reference open-source VPU firmware (Little Kernel ported to VC4/BCM2711 by Kristina Brooks & Michael Cleary / `cleverca22`), containing documented register maps for BCM2835/2711 clocks (`CM_*`), PM (`PM_PROC`), Mailbox (`0x7E00B880`), and ARM64 bring-up.
- **LLVM / Rust:** Experimental `vc4` targets exist, though `vc4-elf-gcc` is currently the most reliable for bare-metal VPU bring-up.

---

## 3. Minimum Viable Open `start4.elf` for Signet

To boot Signet's `build/aarch64-rpi4/kernel8.img` on Cortex-A72 without proprietary `start4.elf`, a minimal open VPU firmware needs **five building blocks**:

### Step 1 — VPU Early Serial (`"Hello from Open VPU!"`)
- The SPI EEPROM (`BOOT_UART=1`) already configures GPIO 14/15 and mini-UART (`0x7E215040`) or PL011 (`0x7E201000`) at 115200 8N1.
- A ~40-line `start4.elf` linked at the VPU SDRAM load address (e.g. `0x1F000000` / `0x3E000000` alias) can immediately write bytes to the UART FIFO and confirm your custom VPU ELF is executing on real BCM2711 silicon.

### Step 2 — Load `kernel8.img` + DTB into ARM Low RAM
- The SPI EEPROM passes a TFTP/boot-config handoff (or you can embed `kernel8.img` + `bcm2711-rpi-4-b.dtb` directly inside `start4.elf` via `vc4-elf-objcopy -I binary` for Milestone 1!).
- Copy `kernel8.img` to ARM physical `0x00080000` and the DTB to `0x02600000` (remembering VPU uncached alias `0xC0000000 + arm_paddr` for the first 1 GiB of SDRAM, followed by a VPU cache flush / uncached write).

### Step 3 — Minimal `armstub8` (Cortex-A72 EL3 → EL2/EL1 Trampoline)
- Place a tiny (~64-byte) AArch64 stub at ARM physical `0x00000000`:
  - Set `CNTFRQ_EL0` (`54_000_000` Hz on BCM2711) and `SCR_EL3` (`NS | RW | HCE | SMD`).
  - Park secondary cores (`MPIDR_EL1 & 3 != 0`) in a `wfe` spin-table loop.
  - Pass DTB address in `x0` and `eret` into `0x00080000` (seL4 `elfloader`).
  - *(Bonus: you can even add a tiny **EL3 PSCI handler** in `armstub8` supporting `PSCI_SYSTEM_RESET` `0x84000009` via BCM2711 PM Watchdog, which Signet's `reboot` command already knows how to invoke via `seL4_CapSMC`!)*

### Step 4 — Release Cortex-A72 from Reset
- Program BCM2711 ARM control & clock registers (`0x7E00B000` / `0xFF800000` ARM local bridge + `CM_ARM` PLL) and de-assert Cortex-A72 reset via `PM_PROC` (`0x7E100110`), setting the A72 reset vector (`RVBAR_EL3`) to `0x00000000`.
- At this point, seL4's `elfloader` boots, starts Signet's `root`, `uartd.elf`, `blkd.elf`, `vfsd.elf`, and `shell.elf` — **100% open source from `start4.elf` up!**

### Step 5 — Minimal Mailbox Property Server on VPU (for `fbd.elf` & Clocks)
- Once Cortex-A72 is running, the VPU enters a lightweight server loop polling the **VideoCore Mailbox** (`0x7E00B880`):
  - **Clocks / Power:** Respond to clock rate queries (EMMC2, UART0, ARM) needed by `blkd.elf` / `uartd.elf`.
  - **HDMI Framebuffer (`0x00040001`):** Allocate a contiguous SDRAM buffer, program the BCM2711 **HVS (Hardware Video Scaler) + PixelValve + HDMI** registers (or delegate them directly to ARM64), and return `(fb_paddr, fb_size, pitch)` to Signet's `fbd.elf`!

---

## 4. Going All the Way Down to Stage-1 (SPI EEPROM)

Once an open `start4.elf` boots Signet reliably:
- The next research frontier is replacing the proprietary **SPI EEPROM (`pieeprom.bin`)** itself (LPDDR4 training + minimal Ethernet/SD loader, building on `rpi-open-firmware` / `lk-overlay`).
- Because the Pi Pico is already on your bench, you can flash `serprog` onto a second Pico (or switch firmware) + attach an **SOIC-8 test clip** to the Pi 4B's Winbond W25Q32 SPI flash (`flashrom -p serprog:dev=/dev/ttyACM0:115200 -r backup.bin` / `-w custom.bin`) so a bad stage-1 image is always recoverable in 10 seconds.

---

## 5. Suggested Milestones

1. **M1 (Weekend):** Build `vc4-elf` cross-compiler, netboot a 50-line `start4.elf` that prints `"Open VPU online"` on `/dev/ttySignetPi4`.
2. **M2:** Embed Signet's `kernel8.img` + DTB + `armstub8`, release Cortex-A72, and reach `signet>` on real Pi 4B hardware with zero proprietary `start4.elf`.
3. **M3:** Add a VPU Mailbox server (clocks + HVS/HDMI framebuffer) so Signet's `fbd.elf` renders its splash via open VPU code.
4. **M4 (Optional):** Add a Signet ARM64 `v3d` compute/3D driver (referencing Mesa's open-source `v3d` 4.2 driver) or step down to open SPI EEPROM stage-1 research.
