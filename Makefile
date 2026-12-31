HOST_ARCH := $(shell uname -m)
ARCH      ?= $(HOST_ARCH)

BUILD_DIR := build/$(ARCH)
DISK_IMG  := build/disk.img

ifeq ($(ARCH),$(HOST_ARCH))
CMAKE_CC_ARGS := -DCMAKE_C_COMPILER=gcc -DCMAKE_ASM_COMPILER=gcc
else
CMAKE_CC_ARGS := -DCROSS_COMPILER_PREFIX=$(ARCH)-unknown-linux-gnu- -DCMAKE_C_COMPILER=$(ARCH)-unknown-linux-gnu-gcc -DCMAKE_ASM_COMPILER=$(ARCH)-unknown-linux-gnu-gcc
endif

.PHONY: all configure build run test test-arch clean

all: build

configure:
	cmake -G Ninja -B $(BUILD_DIR) -S . -DSIGNET_ARCH=$(ARCH) $(CMAKE_CC_ARGS)

build: $(BUILD_DIR)/build.ninja
	ninja -C $(BUILD_DIR)

$(BUILD_DIR)/build.ninja: CMakeLists.txt
	cmake -G Ninja -B $(BUILD_DIR) -S . -DSIGNET_ARCH=$(ARCH) $(CMAKE_CC_ARGS)

$(DISK_IMG):
	mkdir -p build
	dd if=/dev/zero of=$(DISK_IMG) bs=1024 count=1024 status=none

ifeq ($(ARCH),aarch64)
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
else ifeq ($(ARCH),x86_64)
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
else
$(error Unsupported ARCH='$(ARCH)'. Supported: aarch64, x86_64)
endif

test-arch: build
	python3 tests/qemu_smoke.py $(ARCH)

test:
	$(MAKE) ARCH=aarch64 build
	$(MAKE) ARCH=x86_64 build
	python3 tests/qemu_smoke.py aarch64 x86_64

clean:
	rm -rf build
