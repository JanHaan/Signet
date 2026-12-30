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

run: build
	qemu-system-aarch64 \
		-machine virt \
		-cpu cortex-a53 \
		-m size=2048 \
		-nographic \
		-kernel $(IMAGE)

clean:
	rm -rf build
