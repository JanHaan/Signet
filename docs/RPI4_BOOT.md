# Booting Signet on Raspberry Pi 4B (`bcm2711`)

Signet supports **Raspberry Pi 4B** (`BOARD=rpi4`) using seL4's `bcm2711` platform with three isolated hardware drivers:
- **`uartd.elf`** (`src/drivers/pl011`) — BCM2711 PL011 UART0 (`0xFE201000`, GIC-400 SPI IRQ 153).
- **`blkd.elf`** (`src/drivers/sdhci_bcm2711`) — BCM2711 EMMC2 SDHCI 3.0 (`0xFE340000`) backing unmodified `vfsd.elf` (`gefs` CoW B-tree + snapshots + GC) over `sring`. Uses a dedicated MBR partition of type **`0xDA`** ("Non-FS data") for persistent storage, and **automatically falls back to a 256 KiB RAM disk** if no `0xDA` partition is present (so Signet never touches MBR or FAT32 `kernel8.img`).
- **`fbd.elf`** (`src/drivers/rpi_fb`) — VideoCore Mailbox (`0xFE00B000`) allocating a 1280×720×32 linear HDMI framebuffer and drawing the Signet boot splash.

---

## 1. Build `kernel8.img`

By default `RPI4_MEMORY=1024` (1 GB), which works safely on **every** Raspberry Pi 4B model (1 GB, 2 GB, 4 GB, and 8 GB). Once you know your board's RAM size, you can pass `RPI4_MEMORY=2048`, `4096`, or `8192`.

```sh
nix develop --command make ARCH=aarch64 BOARD=rpi4 build
# Optional: specify exact RAM size (in MiB)
# nix develop --command make ARCH=aarch64 BOARD=rpi4 RPI4_MEMORY=4096 configure build
```

This produces **`build/aarch64-rpi4/kernel8.img`**.

---

## 2. Prepare the SD Card (FAT32 Boot Partition)

Start with any standard Raspberry Pi OS boot partition (containing `start4.elf`, `fixup4.dat`, `bcm2711-rpi-4-b.dtb`):

1. Copy **`build/aarch64-rpi4/kernel8.img`** onto the root of the FAT32 boot partition (replacing the existing `kernel8.img`).
2. Set **`config.txt`** on the boot partition to:

```ini
arm_64bit=1
enable_uart=1
dtoverlay=disable-bt
kernel=kernel8.img
```

> `dtoverlay=disable-bt` routes the full **PL011 UART0 (`0xFE201000`)** to GPIO 14/15 at 115200 8N1 so Signet's isolated `uartd.elf` owns the serial console cleanly (while seL4's `serial1` mini-UART remains separate).

---

## 3. Connect Serial Console (3.3V USB-to-TTL)

Wire a **3.3V** USB-to-TTL adapter (e.g. CP2102, FT232, or Raspberry Pi Debug Probe) to the 40-pin GPIO header:

| Raspberry Pi 4B Pin | Function | USB-TTL Adapter |
| :--- | :--- | :--- |
| Pin 6 (or 9/14) | GND | GND |
| Pin 8 (GPIO 14) | TXD (PL011) | RXD |
| Pin 10 (GPIO 15) | RXD (PL011) | TXD |

Open a 115200 8N1 terminal on your host before powering on the Pi:

```sh
screen /dev/ttyUSB0 115200
# or: minicom -b 115200 -D /dev/ttyUSB0
```

Power on the Pi — you should see `[uartd.elf]`, `[blkd.elf]`, `[fbd.elf]`, `[vfsd.elf]`, and the interactive `signet>` prompt (plus the Signet splash on HDMI if a monitor is attached).

---

## 4. Optional: Persistent `gefs` SD Card Partition (`0xDA`)

By default, `blkd.elf` (`sdhci_bcm2711`) scans the SD card's MBR for a partition of type **`0xDA`** ("Non-FS data", ≥ 256 sectors, starting at LBA ≥ 2048). If none exists, it safely falls back to a 256 KiB RAM disk without touching the SD card.

To enable persistent `gefs` storage across reboots, add a small (e.g. 16 MiB) partition of type `0xDA` after the FAT32 boot partition:

```sh
sudo fdisk /dev/sdX
# n  (new primary partition, e.g. partition 2, +16M)
# t  (change type -> partition 2 -> da)
# w  (write partition table)
```

On the next boot, `blkd.elf` will detect the `0xDA` partition, `vfsd.elf` will format it with `gefs` on first mount, and files/snapshots will persist across power cycles.
