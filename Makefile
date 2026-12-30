BUILD_DIR := build/sel4
IMAGE     := $(BUILD_DIR)/images/landin_root-image-arm-qemu-arm-virt

BUILD_X64     := build/sel4-x86_64
KERNEL_X64    := $(BUILD_X64)/images/kernel-x86_64-pc99
ROOT_X64      := $(BUILD_X64)/images/landin_root-image-x86_64-pc99

.PHONY: all configure build run configure-x86_64 build-x86_64 run-x86_64 clean

all: build

configure:
	cmake -G Ninja -B $(BUILD_DIR) -S .

build: $(BUILD_DIR)/build.ninja
	ninja -C $(BUILD_DIR)

$(BUILD_DIR)/build.ninja: CMakeLists.txt
	cmake -G Ninja -B $(BUILD_DIR) -S .

configure-x86_64:
	cmake -G Ninja -B $(BUILD_X64) -S . -DSIGNET_ARCH=x86_64 -DCROSS_COMPILER_PREFIX=x86_64-unknown-linux-gnu-

build-x86_64: $(BUILD_X64)/build.ninja
	ninja -C $(BUILD_X64)

$(BUILD_X64)/build.ninja: CMakeLists.txt
	cmake -G Ninja -B $(BUILD_X64) -S . -DSIGNET_ARCH=x86_64 -DCROSS_COMPILER_PREFIX=x86_64-unknown-linux-gnu-

DISK_IMG  := build/disk.img

$(DISK_IMG):
	mkdir -p build
	dd if=/dev/zero of=$(DISK_IMG) bs=1024 count=1024 status=none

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
		-kernel $(IMAGE)

run-x86_64: build-x86_64 $(DISK_IMG)
	qemu-system-x86_64 \
		-machine pc \
		-cpu max \
		-m 512 \
		-nographic \
		-drive file=$(DISK_IMG),if=none,format=raw,id=hd0 \
		-device virtio-blk-pci,drive=hd0 \
		-virtfs local,path=.,mount_tag=host0,security_model=none,id=host0 \
		-device virtio-9p-pci,fsdev=host0,mount_tag=host0 \
		-kernel $(KERNEL_X64) \
		-initrd $(ROOT_X64)

clean:
	rm -rf build
