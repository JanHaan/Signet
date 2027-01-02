# Raspberry Pi 4B NetBoot & Pi Pico Probe Setup

This guide wires a Raspberry Pi 4B to a TFTP server over Ethernet + a $4 Raspberry Pi Pico dual-CDC probe, giving you **~20-second edit → build → real-hardware boot** cycles and automated `make rpi4-test` runs with zero SD-card swapping.

---

## 1. Hardware Wiring (Pi Pico → Pi 4B, 4 Jumper Wires — No MOSFET)

Power the Pi 4B from its own dedicated **5V / 3A USB-C supply** (do not power it from a USB3 hub port). Plug the Pi Pico into your build/probe host over USB.

| Pi Pico Pin | Function | Connection to Pi 4B |
| :--- | :--- | :--- |
| Pin 1 (`GP0`, UART0 TX) | Serial TX | Pi 4B Pin 10 (`GPIO 15` / RXD) |
| Pin 2 (`GP1`, UART0 RX) | Serial RX | Pi 4B Pin 8 (`GPIO 14` / TXD) |
| Pin 3 (`GND`) | Common Ground | Pi 4B Pin 6 (`GND`) |
| Pin 4 (`GP2`, open-drain) | SoC Reset | Pi 4B **J2 `RUN`** pin (3.3V, next to `GND` on the 3-pin J2 header) |

> **Why `RUN` instead of `GLOBAL_EN`?** `RUN` is a 3.3V SoC reset pin, so `GP2` can drive it directly in software open-drain mode (`GPIO_IN` Hi-Z when idle, `GPIO_OUT` LOW for 250 ms to reset) with **zero extra components**. Do **not** wire `GP2` directly to `GLOBAL_EN` (which is pulled up to 5V). Keep `POWER_OFF_ON_HALT=0` in the EEPROM config below so `RUN` always wakes the Pi.

---

## 2. Build & Flash the Pi Pico Dual-CDC Probe

The firmware in [`tools/pico_probe/`](../tools/pico_probe/) exposes two USB-CDC serial ports over one cable:
- **Interface 0 (`/dev/ttySignetPi4`):** 115200 8N1 UART bridge to Pi 4B PL011 (opening/closing never glitches reset).
- **Interface 1 (`/dev/ttySignetPi4Ctl`):** Line-oriented control channel (`RESET`, `HOLD`, `RELEASE`, `PING`).

```sh
git clone --depth 1 https://github.com/raspberrypi/pico-sdk.git ~/scratch/pico-sdk
git -C ~/scratch/pico-sdk submodule update --init lib/tinyusb
export PICO_SDK_PATH=~/scratch/pico-sdk

cmake -B /tmp/pico_probe_build -S tools/pico_probe
cmake --build /tmp/pico_probe_build -j
# Hold BOOTSEL on the Pico while plugging into USB, then copy:
cp /tmp/pico_probe_build/signet_pico_probe.uf2 /run/media/$USER/RPI-RP2/
```

### Stable `udev` symlinks on the probe host

Create `/etc/udev/rules.d/99-signet-pi4.rules` (or add to `services.udev.extraRules` on NixOS):

```udev
SUBSYSTEM=="tty", ATTRS{idVendor}=="2e8a", ATTRS{idProduct}=="4005", ENV{ID_USB_INTERFACE_NUM}=="00", SYMLINK+="ttySignetPi4", MODE="0666"
SUBSYSTEM=="tty", ATTRS{idVendor}=="2e8a", ATTRS{idProduct}=="4005", ENV{ID_USB_INTERFACE_NUM}=="02", SYMLINK+="ttySignetPi4Ctl", MODE="0666"
```

Verify the control channel:
```sh
printf 'PING\n' > /dev/ttySignetPi4Ctl
# Replies: PONG signet-pico-probe
```

---

## 3. One-Time Pi 4B EEPROM Config

Configure the Pi 4B SPI EEPROM either from Raspberry Pi OS (`sudo -E rpi-eeprom-config --edit`) or by booting once from a FAT32 SD card containing `recovery.bin`, `recovery.dat` (required by modern `rpi-eeprom` releases), `pieeprom.upd`, and `pieeprom.sig`:
```ini
[all]
BOOT_UART=1
WAKE_ON_GPIO=1
POWER_OFF_ON_HALT=0
BOOT_ORDER=0xf12
TFTP_IP=<tftp-server-ip>
TFTP_PREFIX=1
TFTP_PREFIX_STR=signet-pi4/
```
(`BOOT_ORDER=0xf12` tries Network `2` first, then SD `1`, and loops `f` on failure. `BOOT_UART=1` prints EEPROM + TFTP progress over UART0 at 115200. `TFTP_PREFIX=1` + `TFTP_PREFIX_STR=signet-pi4/` scopes all TFTP requests under a `signet-pi4/` subdirectory so the TFTP server can be shared with other Pis.)

> **Optional persistent `gefs` SD card:** Leave an SD card in the Pi 4B containing **only a type `0xDA` partition** (no FAT32 boot files). The Pi will always netboot `kernel8.img` from your TFTP server, while `blkd.elf` (`sdhci_bcm2711`) still mounts the `0xDA` partition for persistent storage across reboots.

---

## 4. TFTP Directory (`/srv/tftp/signet-pi4/`)

Required files (copied from Raspberry Pi OS firmware / `raspberrypifw`):
- `start4.elf`
- `fixup4.dat`
- `bcm2711-rpi-4-b.dtb`
- `overlays/disable-bt.dtbo` (and `overlays/overlay_map.dtb`) — required so `dtoverlay=disable-bt` routes PL011 UART0 to GPIO 14/15!
- `config.txt`:
  ```ini
  arm_64bit=1
  enable_gic=1
  enable_uart=1
  dtoverlay=disable-bt
  kernel=kernel8.img
  ```
- `kernel8.img` (staged atomically by `tools/rpi4_rig.py deploy` / `make rpi4-deploy`)

---

## 5. Fast Development Loop

For remote rigs (where your TFTP server and/or Pi Pico probe live on other SSH hosts), copy [`.rpi4-rig.env.example`](../.rpi4-rig.env.example) to `.rpi4-rig.env` (gitignored) and set `RPI4_TFTP_HOST` and `RPI4_PROBE_HOST`. Leave them empty for a local single-host setup.

`tools/rpi4_rig.py` stages `kernel8.img` atomically and takes an exclusive `flock` on the probe host so concurrent runs never collide:

```sh
# Check Pi Pico probe health (PONG signet-pico-probe):
make rpi4-ping

# Build kernel8.img, atomically stage to TFTP, pulse J2 RUN reset, and stream UART until prompt:
nix develop --command make rpi4-boot

# Build, deploy, reset, and run the full automated hardware smoke suite:
nix develop --command make rpi4-test

# Open an interactive 115200 8N1 serial console (Ctrl-] to exit):
make rpi4-console

# Run a single shell command on an already-booted Pi 4B:
python3 tools/rpi4_rig.py cmd "ps"
```
