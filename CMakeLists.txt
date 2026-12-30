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

set(HELLO_ASM "${CMAKE_CURRENT_BINARY_DIR}/hello.s")
set(HELLO_CAPS_ASM "${CMAKE_CURRENT_BINARY_DIR}/hello_caps.s")
set(HELLO_CAPS_O "${CMAKE_CURRENT_BINARY_DIR}/hello_caps.o")
set(HELLO_ELF "${CMAKE_CURRENT_BINARY_DIR}/hello.elf")
set(HELLO_OBJ "${CMAKE_CURRENT_BINARY_DIR}/hello_elf.o")
add_custom_command(
    OUTPUT "${HELLO_ASM}"
    COMMAND refine compile --target=linux-arm64 --emit=asm
            "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/hello.ldn" -o "${HELLO_ASM}"
    DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/hello.ldn"
    COMMENT "Compiling Signet userland app hello.ldn to arm64 assembly"
)
add_custom_command(
    OUTPUT "${HELLO_CAPS_ASM}"
    COMMAND refine compile --target=linux-arm64 --emit=asm
            "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/hello_caps.ldn" -o "${HELLO_CAPS_ASM}"
    DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/hello_caps.ldn"
    COMMENT "Compiling Signet capability manifest hello_caps.ldn"
)
add_custom_command(
    OUTPUT "${HELLO_CAPS_O}"
    COMMAND gcc -c "${HELLO_CAPS_ASM}" -o "${HELLO_CAPS_O}"
    DEPENDS "${HELLO_CAPS_ASM}"
    COMMENT "Assembling hello_caps.o"
)
add_custom_command(
    OUTPUT "${HELLO_ELF}"
    COMMAND gcc -nostdlib -nostartfiles -static -Wl,-e,_start -Wl,--allow-multiple-definition
            -T "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/user.ld"
            "${HELLO_ASM}" "${HELLO_CAPS_O}" -o "${HELLO_ELF}"
    DEPENDS "${HELLO_ASM}" "${HELLO_CAPS_O}" "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/user.ld"
    COMMENT "Linking standalone Signet binary hello.elf with .signet.caps"
)
add_custom_command(
    OUTPUT "${HELLO_OBJ}"
    COMMAND objcopy -I binary -O elf64-littleaarch64 -B aarch64
            hello.elf "${HELLO_OBJ}"
    WORKING_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}"
    DEPENDS "${HELLO_ELF}"
    COMMENT "Embedding hello.elf into root task initrd object"
)

set(EDIT_ASM "${CMAKE_CURRENT_BINARY_DIR}/edit.s")
set(EDIT_CAPS_ASM "${CMAKE_CURRENT_BINARY_DIR}/edit_caps.s")
set(EDIT_CAPS_O "${CMAKE_CURRENT_BINARY_DIR}/edit_caps.o")
set(EDIT_ELF "${CMAKE_CURRENT_BINARY_DIR}/edit.elf")
set(EDIT_OBJ "${CMAKE_CURRENT_BINARY_DIR}/edit_elf.o")
add_custom_command(
    OUTPUT "${EDIT_ASM}"
    COMMAND refine compile --target=linux-arm64 --emit=asm
            "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/edit.ldn" -o "${EDIT_ASM}"
    DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/edit.ldn"
    COMMENT "Compiling Signet userland app edit.ldn to arm64 assembly"
)
add_custom_command(
    OUTPUT "${EDIT_CAPS_ASM}"
    COMMAND refine compile --target=linux-arm64 --emit=asm
            "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/edit_caps.ldn" -o "${EDIT_CAPS_ASM}"
    DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/edit_caps.ldn"
    COMMENT "Compiling Signet capability manifest edit_caps.ldn"
)
add_custom_command(
    OUTPUT "${EDIT_CAPS_O}"
    COMMAND gcc -c "${EDIT_CAPS_ASM}" -o "${EDIT_CAPS_O}"
    DEPENDS "${EDIT_CAPS_ASM}"
    COMMENT "Assembling edit_caps.o"
)
add_custom_command(
    OUTPUT "${EDIT_ELF}"
    COMMAND gcc -nostdlib -nostartfiles -static -Wl,-e,_start -Wl,--allow-multiple-definition
            -T "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/user.ld"
            "${EDIT_ASM}" "${EDIT_CAPS_O}" -o "${EDIT_ELF}"
    DEPENDS "${EDIT_ASM}" "${EDIT_CAPS_O}" "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/user.ld"
    COMMENT "Linking standalone Signet binary edit.elf with .signet.caps"
)
add_custom_command(
    OUTPUT "${EDIT_OBJ}"
    COMMAND objcopy -I binary -O elf64-littleaarch64 -B aarch64
            edit.elf "${EDIT_OBJ}"
    WORKING_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}"
    DEPENDS "${EDIT_ELF}"
    COMMENT "Embedding edit.elf into root task initrd object"
)

set(ROOT_ASM "${CMAKE_CURRENT_BINARY_DIR}/root.s")
add_custom_command(
    OUTPUT "${ROOT_ASM}"
    COMMAND refine compile --target=linux-arm64 --emit=asm
            "${CMAKE_CURRENT_SOURCE_DIR}/src/root/main.ldn" -o "${ROOT_ASM}"
    DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/src/root/main.ldn"
    COMMENT "Compiling Landin root task to arm64 assembly"
)

add_executable(landin_root
    "${ROOT_ASM}"
    "${HELLO_OBJ}"
    "${EDIT_OBJ}"
)
set_target_properties(landin_root PROPERTIES
    LINKER_LANGUAGE C
    LINK_FLAGS "-nostdlib -nostartfiles -static -Wl,-e,_sel4_start -T ${CMAKE_CURRENT_SOURCE_DIR}/src/root/linker.ld"
)

include(rootserver)
DeclareRootserver(landin_root)
