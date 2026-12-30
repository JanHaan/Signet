cmake_minimum_required(VERSION 3.16)
project(signet C ASM)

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

set(SIGNET_LIB_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/lib")
file(GLOB_RECURSE SIGNET_LIB_SOURCES "${SIGNET_LIB_ROOT}/*.ldn")

function(add_signet_app NAME SRC_DIR)
    set(APP_ASM "${CMAKE_CURRENT_BINARY_DIR}/${NAME}.s")
    set(CAPS_ASM "${CMAKE_CURRENT_BINARY_DIR}/${NAME}_caps.s")
    set(CAPS_O "${CMAKE_CURRENT_BINARY_DIR}/${NAME}_caps.o")
    set(APP_ELF "${CMAKE_CURRENT_BINARY_DIR}/${NAME}.elf")

    add_custom_command(
        OUTPUT "${APP_ASM}"
        COMMAND refine compile --target=linux-arm64 --root=signet/lib=${SIGNET_LIB_ROOT}
                --emit=asm "${SRC_DIR}/${NAME}.ldn" -o "${APP_ASM}"
        DEPENDS "${SRC_DIR}/${NAME}.ldn" ${SIGNET_LIB_SOURCES}
        COMMENT "Compiling Signet app ${NAME}.ldn"
    )
    add_custom_command(
        OUTPUT "${CAPS_ASM}"
        COMMAND refine compile --target=linux-arm64 --emit=asm
                "${SRC_DIR}/${NAME}_caps.ldn" -o "${CAPS_ASM}"
        DEPENDS "${SRC_DIR}/${NAME}_caps.ldn"
        COMMENT "Compiling .signet.caps manifest for ${NAME}"
    )
    add_custom_command(
        OUTPUT "${CAPS_O}"
        COMMAND gcc -c "${CAPS_ASM}" -o "${CAPS_O}"
        DEPENDS "${CAPS_ASM}"
        COMMENT "Assembling ${NAME}_caps.o"
    )
    add_custom_command(
        OUTPUT "${APP_ELF}"
        COMMAND gcc -nostdlib -nostartfiles -static -Wl,-e,_start -Wl,--allow-multiple-definition
                -T "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/user.ld"
                "${APP_ASM}" "${CAPS_O}" -o "${APP_ELF}"
        DEPENDS "${APP_ASM}" "${CAPS_O}" "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/user.ld"
        COMMENT "Linking Signet binary ${NAME}.elf with .signet.caps"
    )
endfunction()

add_signet_app(uartd  "${CMAKE_CURRENT_SOURCE_DIR}/src/drivers/uartd")
add_signet_app(blkd   "${CMAKE_CURRENT_SOURCE_DIR}/src/drivers/blkd")
add_signet_app(ninepd "${CMAKE_CURRENT_SOURCE_DIR}/src/drivers/ninepd")
add_signet_app(vfsd   "${CMAKE_CURRENT_SOURCE_DIR}/src/services/vfsd")
add_signet_app(hello  "${CMAKE_CURRENT_SOURCE_DIR}/src/apps")
add_signet_app(edit   "${CMAKE_CURRENT_SOURCE_DIR}/src/apps")
add_signet_app(shell  "${CMAKE_CURRENT_SOURCE_DIR}/src/apps")

# Pack all standalone Signet driver, service, and userland ELFs into a USTAR tar initrd
set(INITRD_TAR "${CMAKE_CURRENT_BINARY_DIR}/initrd.tar")
set(INITRD_OBJ "${CMAKE_CURRENT_BINARY_DIR}/initrd_tar.o")
add_custom_command(
    OUTPUT "${INITRD_TAR}"
    COMMAND tar --format=ustar -cf "${INITRD_TAR}" uartd.elf blkd.elf ninepd.elf vfsd.elf hello.elf edit.elf shell.elf
    WORKING_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}"
    DEPENDS
        "${CMAKE_CURRENT_BINARY_DIR}/uartd.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/blkd.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/ninepd.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/vfsd.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/hello.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/edit.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/shell.elf"
    COMMENT "Packing USTAR tar initrd (uartd, blkd, ninepd, vfsd, hello, edit, shell)"
)
add_custom_command(
    OUTPUT "${INITRD_OBJ}"
    COMMAND objcopy -I binary -O elf64-littleaarch64 -B aarch64
            initrd.tar "${INITRD_OBJ}"
    WORKING_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}"
    DEPENDS "${INITRD_TAR}"
    COMMENT "Embedding initrd.tar into root task"
)

set(ROOT_ASM "${CMAKE_CURRENT_BINARY_DIR}/root.s")
add_custom_command(
    OUTPUT "${ROOT_ASM}"
    COMMAND refine compile --target=linux-arm64 --root=signet/lib=${SIGNET_LIB_ROOT}
            --emit=asm "${CMAKE_CURRENT_SOURCE_DIR}/src/root/main.ldn" -o "${ROOT_ASM}"
    DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/src/root/main.ldn" ${SIGNET_LIB_SOURCES}
    COMMENT "Compiling Signet root task to arm64 assembly"
)

add_executable(landin_root
    "${ROOT_ASM}"
    "${INITRD_OBJ}"
)
set_target_properties(landin_root PROPERTIES
    LINKER_LANGUAGE C
    LINK_FLAGS "-nostdlib -nostartfiles -static -Wl,-e,_sel4_start -T ${CMAKE_CURRENT_SOURCE_DIR}/src/root/linker.ld"
)

include(rootserver)
DeclareRootserver(landin_root)
