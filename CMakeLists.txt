cmake_minimum_required(VERSION 3.16)
project(signet C ASM)

set(SIGNET_ARCH "aarch64" CACHE STRING "Target architecture: aarch64 or x86_64")
set(KERNEL_PATH "${CMAKE_CURRENT_SOURCE_DIR}/third_party/seL4" CACHE PATH "")
set(ELF_LOADER_PATH "${CMAKE_CURRENT_SOURCE_DIR}/third_party/seL4_tools/elfloader-tool" CACHE PATH "")
set(CMAKE_TOOL_PATH "${CMAKE_CURRENT_SOURCE_DIR}/third_party/seL4_tools/cmake-tool" CACHE PATH "")

list(APPEND CMAKE_MODULE_PATH "${CMAKE_TOOL_PATH}/helpers" "${KERNEL_PATH}")

set(KernelDebugBuild ON CACHE BOOL "" FORCE)
set(KernelPrinting ON CACHE BOOL "" FORCE)
set(KernelVerificationBuild OFF CACHE BOOL "" FORCE)

if(SIGNET_ARCH STREQUAL "x86_64")
    set(KernelArch x86 CACHE STRING "" FORCE)
    set(KernelSel4Arch x86_64 CACHE STRING "" FORCE)
    set(KernelPlatform pc99 CACHE STRING "" FORCE)
    set(KernelSupportPCID OFF CACHE BOOL "" FORCE)
    set(SIGNET_REFINE_TARGET "linux-x86-64")
    set(SIGNET_CC "x86_64-unknown-linux-gnu-gcc")
    set(SIGNET_OBJCOPY "x86_64-unknown-linux-gnu-objcopy")
    set(SIGNET_OBJCOPY_FMT "elf64-x86-64")
    set(SIGNET_OBJCOPY_ARCH "i386:x86-64")
else()
    set(KernelArch arm CACHE STRING "" FORCE)
    set(KernelSel4Arch aarch64 CACHE STRING "" FORCE)
    set(KernelPlatform qemu-arm-virt CACHE STRING "" FORCE)
    set(ElfloaderImage "elf" CACHE STRING "" FORCE)
    set(SIGNET_REFINE_TARGET "linux-arm64")
    set(SIGNET_CC "gcc")
    set(SIGNET_OBJCOPY "objcopy")
    set(SIGNET_OBJCOPY_FMT "elf64-littleaarch64")
    set(SIGNET_OBJCOPY_ARCH "aarch64")
endif()

# Stage arch-specific `signet/lib` root mapping `sel4` and `board` to `arch/<arch>/`
set(SIGNET_LIB_ROOT "${CMAKE_CURRENT_BINARY_DIR}/lib_root")
file(MAKE_DIRECTORY "${SIGNET_LIB_ROOT}")
execute_process(COMMAND ln -sfn "${CMAKE_CURRENT_SOURCE_DIR}/arch/${SIGNET_ARCH}/sel4" "${SIGNET_LIB_ROOT}/sel4")
execute_process(COMMAND ln -sfn "${CMAKE_CURRENT_SOURCE_DIR}/arch/${SIGNET_ARCH}/board" "${SIGNET_LIB_ROOT}/board")
execute_process(COMMAND ln -sfn "${CMAKE_CURRENT_SOURCE_DIR}/lib/ipc" "${SIGNET_LIB_ROOT}/ipc")
execute_process(COMMAND ln -sfn "${CMAKE_CURRENT_SOURCE_DIR}/lib/tar" "${SIGNET_LIB_ROOT}/tar")
execute_process(COMMAND ln -sfn "${CMAKE_CURRENT_SOURCE_DIR}/lib/sring" "${SIGNET_LIB_ROOT}/sring")
execute_process(COMMAND ln -sfn "${CMAKE_CURRENT_SOURCE_DIR}/lib/rootcore" "${SIGNET_LIB_ROOT}/rootcore")

include(application_settings)

add_subdirectory("${KERNEL_PATH}" seL4)
add_subdirectory("${KERNEL_PATH}/libsel4" libsel4)
if(NOT SIGNET_ARCH STREQUAL "x86_64")
    add_subdirectory("${CMAKE_CURRENT_SOURCE_DIR}/third_party/util_libs/libcpio" libcpio)
    add_subdirectory("${ELF_LOADER_PATH}" elfloader-tool)
endif()

file(GLOB_RECURSE SIGNET_LIB_SOURCES
    "${CMAKE_CURRENT_SOURCE_DIR}/lib/*.ldn"
    "${CMAKE_CURRENT_SOURCE_DIR}/arch/${SIGNET_ARCH}/*.ldn"
)

# Pure-Landin arch-specific userland `_start` trampoline (`arch/<arch>/crt0/crt0.ldn`)
set(CRT0_SRC "${CMAKE_CURRENT_SOURCE_DIR}/arch/${SIGNET_ARCH}/crt0/crt0.ldn")
set(CRT0_ASM "${CMAKE_CURRENT_BINARY_DIR}/crt0.s")
set(CRT0_O "${CMAKE_CURRENT_BINARY_DIR}/crt0.o")
add_custom_command(
    OUTPUT "${CRT0_ASM}"
    COMMAND refine compile --target=${SIGNET_REFINE_TARGET} --emit=asm "${CRT0_SRC}" -o "${CRT0_ASM}"
    DEPENDS "${CRT0_SRC}"
    COMMENT "Compiling pure-Landin crt0 (${SIGNET_ARCH})"
)
add_custom_command(
    OUTPUT "${CRT0_O}"
    COMMAND ${SIGNET_CC} -c "${CRT0_ASM}" -o "${CRT0_O}"
    DEPENDS "${CRT0_ASM}"
    COMMENT "Assembling crt0.o (${SIGNET_ARCH})"
)

function(add_signet_app NAME SRC_DIR)
    set(APP_ASM "${CMAKE_CURRENT_BINARY_DIR}/${NAME}.s")
    set(CAPS_ASM "${CMAKE_CURRENT_BINARY_DIR}/${NAME}_caps.s")
    set(CAPS_O "${CMAKE_CURRENT_BINARY_DIR}/${NAME}_caps.o")
    set(APP_ELF "${CMAKE_CURRENT_BINARY_DIR}/${NAME}.elf")

    add_custom_command(
        OUTPUT "${APP_ASM}"
        COMMAND refine compile --target=${SIGNET_REFINE_TARGET} --root=signet/lib=${SIGNET_LIB_ROOT}
                --emit=asm "${SRC_DIR}/${NAME}.ldn" -o "${APP_ASM}"
        DEPENDS "${SRC_DIR}/${NAME}.ldn" ${SIGNET_LIB_SOURCES}
        COMMENT "Compiling Signet app ${NAME}.ldn (${SIGNET_ARCH})"
    )
    add_custom_command(
        OUTPUT "${CAPS_ASM}"
        COMMAND refine compile --target=${SIGNET_REFINE_TARGET} --emit=asm
                "${SRC_DIR}/${NAME}_caps.ldn" -o "${CAPS_ASM}"
        DEPENDS "${SRC_DIR}/${NAME}_caps.ldn"
        COMMENT "Compiling .signet.caps manifest for ${NAME}"
    )
    add_custom_command(
        OUTPUT "${CAPS_O}"
        COMMAND ${SIGNET_CC} -c "${CAPS_ASM}" -o "${CAPS_O}"
        DEPENDS "${CAPS_ASM}"
        COMMENT "Assembling ${NAME}_caps.o"
    )
    add_custom_command(
        OUTPUT "${APP_ELF}"
        COMMAND ${SIGNET_CC} -nostdlib -nostartfiles -static -Wl,-e,_start -Wl,--allow-multiple-definition
                -T "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/user.ld"
                "${CRT0_O}" "${APP_ASM}" "${CAPS_O}" -o "${APP_ELF}"
        DEPENDS "${CRT0_O}" "${APP_ASM}" "${CAPS_O}" "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/user.ld"
        COMMENT "Linking Signet binary ${NAME}.elf (${SIGNET_ARCH})"
    )
endfunction()

# Hardware drivers selected per platform; services & apps are 100% arch-independent
if(SIGNET_ARCH STREQUAL "x86_64")
    add_signet_app(uartd  "${CMAKE_CURRENT_SOURCE_DIR}/src/drivers/uart16550")
    add_signet_app(blkd   "${CMAKE_CURRENT_SOURCE_DIR}/src/drivers/virtio_pci_blk")
    add_signet_app(ninepd "${CMAKE_CURRENT_SOURCE_DIR}/src/drivers/virtio_pci_9p")
    set(PLATFORM_INITRD_FILES uartd.elf blkd.elf ninepd.elf)
    set(PLATFORM_INITRD_DEPS
        "${CMAKE_CURRENT_BINARY_DIR}/uartd.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/blkd.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/ninepd.elf"
    )
else()
    add_signet_app(uartd  "${CMAKE_CURRENT_SOURCE_DIR}/src/drivers/pl011")
    add_signet_app(blkd   "${CMAKE_CURRENT_SOURCE_DIR}/src/drivers/virtio_mmio_blk")
    add_signet_app(ninepd "${CMAKE_CURRENT_SOURCE_DIR}/src/drivers/virtio_mmio_9p")
    set(PLATFORM_INITRD_FILES uartd.elf blkd.elf ninepd.elf)
    set(PLATFORM_INITRD_DEPS
        "${CMAKE_CURRENT_BINARY_DIR}/uartd.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/blkd.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/ninepd.elf"
    )
endif()

add_signet_app(vfsd  "${CMAKE_CURRENT_SOURCE_DIR}/src/services/vfsd")
add_signet_app(hello "${CMAKE_CURRENT_SOURCE_DIR}/src/apps")
add_signet_app(edit  "${CMAKE_CURRENT_SOURCE_DIR}/src/apps")
add_signet_app(shell "${CMAKE_CURRENT_SOURCE_DIR}/src/apps")

set(INITRD_FILES ${PLATFORM_INITRD_FILES} vfsd.elf hello.elf edit.elf shell.elf)
set(INITRD_DEPS
    ${PLATFORM_INITRD_DEPS}
    "${CMAKE_CURRENT_BINARY_DIR}/vfsd.elf"
    "${CMAKE_CURRENT_BINARY_DIR}/hello.elf"
    "${CMAKE_CURRENT_BINARY_DIR}/edit.elf"
    "${CMAKE_CURRENT_BINARY_DIR}/shell.elf"
)

set(INITRD_TAR "${CMAKE_CURRENT_BINARY_DIR}/initrd.tar")
set(INITRD_OBJ "${CMAKE_CURRENT_BINARY_DIR}/initrd_tar.o")
add_custom_command(
    OUTPUT "${INITRD_TAR}"
    COMMAND tar --format=ustar -cf "${INITRD_TAR}" ${INITRD_FILES}
    WORKING_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}"
    DEPENDS ${INITRD_DEPS}
    COMMENT "Packing USTAR tar initrd (${SIGNET_ARCH})"
)
add_custom_command(
    OUTPUT "${INITRD_OBJ}"
    COMMAND ${SIGNET_OBJCOPY} -I binary -O ${SIGNET_OBJCOPY_FMT} -B ${SIGNET_OBJCOPY_ARCH}
            initrd.tar "${INITRD_OBJ}"
    WORKING_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}"
    DEPENDS "${INITRD_TAR}"
    COMMENT "Embedding initrd.tar into root task (${SIGNET_ARCH})"
)

set(ROOT_ASM "${CMAKE_CURRENT_BINARY_DIR}/root.s")
add_custom_command(
    OUTPUT "${ROOT_ASM}"
    COMMAND refine compile --target=${SIGNET_REFINE_TARGET} --root=signet/lib=${SIGNET_LIB_ROOT}
            --emit=asm "${CMAKE_CURRENT_SOURCE_DIR}/src/root/main.ldn" -o "${ROOT_ASM}"
    DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/src/root/main.ldn" ${SIGNET_LIB_SOURCES}
    COMMENT "Compiling Signet root task (${SIGNET_ARCH})"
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
