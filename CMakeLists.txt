cmake_minimum_required(VERSION 3.16)
project(landin-os C ASM)

set(KERNEL_PATH "${CMAKE_CURRENT_SOURCE_DIR}/third_party/seL4" CACHE PATH "")
set(ELF_LOADER_PATH "${CMAKE_CURRENT_SOURCE_DIR}/third_party/seL4_tools/elfloader-tool" CACHE PATH "")
set(CMAKE_TOOL_PATH "${CMAKE_CURRENT_SOURCE_DIR}/third_party/seL4_tools/cmake-tool" CACHE PATH "")

list(APPEND CMAKE_MODULE_PATH "${CMAKE_TOOL_PATH}/helpers" "${KERNEL_PATH}")

set(KernelArch arm CACHE STRING "" FORCE)
set(KernelSel4Arch aarch64 CACHE STRING "" FORCE)
set(KernelPlatform qemu-arm-virt CACHE STRING "" FORCE)
set(KernelDebugBuild ON CACHE BOOL "" FORCE)
set(KernelPrinting ON CACHE BOOL "" FORCE)
set(KernelVerificationBuild OFF CACHE BOOL "" FORCE)
set(ElfloaderImage "elf" CACHE STRING "" FORCE)

include(application_settings)

add_subdirectory("${KERNEL_PATH}" seL4)
add_subdirectory("${KERNEL_PATH}/libsel4" libsel4)
add_subdirectory("${CMAKE_CURRENT_SOURCE_DIR}/third_party/util_libs/libcpio" libcpio)
add_subdirectory("${ELF_LOADER_PATH}" elfloader-tool)

set(ROOT_ASM "${CMAKE_CURRENT_BINARY_DIR}/root.s")
add_custom_command(
    OUTPUT "${ROOT_ASM}"
    COMMAND refine compile --target=linux-arm64 --emit=asm
            "${CMAKE_CURRENT_SOURCE_DIR}/src/root/main.ldn" -o "${ROOT_ASM}"
    DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/src/root/main.ldn"
    COMMENT "Compiling Landin root task to arm64 assembly"
)

add_executable(landin_root
    "${CMAKE_CURRENT_SOURCE_DIR}/src/root/start.S"
    "${ROOT_ASM}"
)
set_target_properties(landin_root PROPERTIES
    LINKER_LANGUAGE C
    LINK_FLAGS "-nostdlib -nostartfiles -static -T ${CMAKE_CURRENT_SOURCE_DIR}/src/root/linker.ld"
)

include(rootserver)
DeclareRootserver(landin_root)
