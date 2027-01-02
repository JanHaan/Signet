HOST_ARCH := $(shell uname -m)
ARCH      ?= $(HOST_ARCH)
RPI4_MEMORY ?= 1024
RPI4_TFTP_HOST ?=
RPI4_TFTP_DIR ?= /srv/tftp/signet-pi4
RPI4_PROBE_HOST ?=
RPI4_SERIAL ?= /dev/ttySignetPi4
RPI4_CTL ?= /dev/ttySignetPi4Ctl
RPI4_RIG_ARGS := --tftp-dir "$(RPI4_TFTP_DIR)" --serial "$(RPI4_SERIAL)" --ctl "$(RPI4_CTL)"
ifneq ($(RPI4_TFTP_HOST),)
RPI4_RIG_ARGS += --tftp-host "$(RPI4_TFTP_HOST)"
endif
ifneq ($(RPI4_PROBE_HOST),)
RPI4_RIG_ARGS += --probe-host "$(RPI4_PROBE_HOST)"
endif

ifeq ($(BOARD),)
  ifeq ($(ARCH),aarch64)
    BOARD := qemu-arm-virt
  else ifeq ($(ARCH),x86_64)
    BOARD := pc99
  else
    $(error Unsupported ARCH='$(ARCH)'. Supported: aarch64, x86_64)
  endif
endif

BUILD_DIR := build/$(ARCH)-$(BOARD)
DISK_IMG  := build/disk.img

ifeq ($(ARCH),$(HOST_ARCH))
CMAKE_CC_ARGS := -DCROSS_COMPILER_PREFIX= -DCMAKE_C_COMPILER=gcc -DCMAKE_ASM_COMPILER=gcc
else
CMAKE_CC_ARGS := -DCROSS_COMPILER_PREFIX=$(ARCH)-unknown-linux-gnu- -DCMAKE_C_COMPILER=$(ARCH)-unknown-linux-gnu-gcc -DCMAKE_ASM_COMPILER=$(ARCH)-unknown-linux-gnu-gcc
endif

CMAKE_BOARD_ARGS := -DSIGNET_ARCH=$(ARCH) -DSIGNET_BOARD=$(BOARD)
ifeq ($(BOARD),rpi4)
CMAKE_BOARD_ARGS += -DRPI4_MEMORY=$(RPI4_MEMORY)
endif

.PHONY: all configure build run test test-arch rpi4-deploy rpi4-netboot rpi4-boot rpi4-console rpi4-reset rpi4-ping rpi4-test clean

all: build

configure:
	cmake -G Ninja -B $(BUILD_DIR) -S . $(CMAKE_BOARD_ARGS) $(CMAKE_CC_ARGS)

build: $(BUILD_DIR)/build.ninja
	ninja -C $(BUILD_DIR)

$(BUILD_DIR)/build.ninja: CMakeLists.txt
	cmake -G Ninja -B $(BUILD_DIR) -S . $(CMAKE_BOARD_ARGS) $(CMAKE_CC_ARGS)

$(DISK_IMG):
	mkdir -p build
	dd if=/dev/zero of=$(DISK_IMG) bs=1024 count=1024 status=none

ifeq ($(BOARD),qemu-arm-virt)
run: build $(DISK_IMG)
	qemu-system-aarch64 \
		-machine virt \
		-cpu cortex-a53 \
		-m size=2048 \
		-nographic \
		-global virtio-mmio.force-legacy=false \
		-drive file=$(DISK_IMG),if=none,format=raw,id=hd0 \
		-device virtio-blk-device,drive=hd0 \
		-virtfs local,path=.,mount_tag=host0,security_model=none,id=host0 \
		-device virtio-9p-device,fsdev=host0,mount_tag=host0 \
		-kernel $(BUILD_DIR)/images/landin_root-image-arm-qemu-arm-virt
else ifeq ($(BOARD),pc99)
run: build $(DISK_IMG)
	qemu-system-x86_64 \
		-machine pc \
		-cpu max \
		-m 512 \
		-nographic \
		-drive file=$(DISK_IMG),if=none,format=raw,id=hd0 \
		-device virtio-blk-pci,drive=hd0 \
		-virtfs local,path=.,mount_tag=host0,security_model=none,id=host0 \
		-device virtio-9p-pci,fsdev=host0,mount_tag=host0 \
		-kernel $(BUILD_DIR)/images/kernel-x86_64-pc99 \
		-initrd $(BUILD_DIR)/images/landin_root-image-x86_64-pc99
else ifeq ($(BOARD),rpi4)
run: build
	@echo "Built Raspberry Pi 4B boot image: $(BUILD_DIR)/kernel8.img"
	@echo "Copy $(BUILD_DIR)/kernel8.img to your SD card FAT32 boot partition (see docs/RPI4_BOOT.md)."
else
$(error Unsupported BOARD='$(BOARD)'. Supported: qemu-arm-virt, rpi4, pc99)
endif

test-arch: build
	python3 tests/qemu_smoke.py $(ARCH)

test:
	$(MAKE) ARCH=aarch64 BOARD=qemu-arm-virt build
	$(MAKE) ARCH=x86_64 BOARD=pc99 build
	python3 tests/qemu_smoke.py aarch64 x86_64

rpi4-deploy:
	$(MAKE) ARCH=aarch64 BOARD=rpi4 RPI4_MEMORY=$(RPI4_MEMORY) build
	python3 tools/rpi4_rig.py $(RPI4_RIG_ARGS) deploy

rpi4-netboot: rpi4-deploy
	python3 tools/rpi4_rig.py $(RPI4_RIG_ARGS) reset

rpi4-boot: rpi4-deploy
	python3 tools/rpi4_rig.py $(RPI4_RIG_ARGS) boot

rpi4-console:
	python3 tools/rpi4_rig.py $(RPI4_RIG_ARGS) console

rpi4-reset:
	python3 tools/rpi4_rig.py $(RPI4_RIG_ARGS) reset

rpi4-ping:
	python3 tools/rpi4_rig.py $(RPI4_RIG_ARGS) ping

rpi4-test: rpi4-deploy
	python3 tools/rpi4_rig.py $(RPI4_RIG_ARGS) smoke -v

clean:
	rm -rf build
