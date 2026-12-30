BUILD_DIR := build/sel4
IMAGE     := $(BUILD_DIR)/images/landin_root-image-arm-qemu-arm-virt

.PHONY: all configure build run clean

all: build

configure:
	cmake -G Ninja -B $(BUILD_DIR) -S .

build: $(BUILD_DIR)/build.ninja
	ninja -C $(BUILD_DIR)

$(BUILD_DIR)/build.ninja: CMakeLists.txt
	cmake -G Ninja -B $(BUILD_DIR) -S .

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

clean:
	rm -rf build
