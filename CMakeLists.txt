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
    set(SIGNET_CRT0 "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/crt0_x86_64.S")
    set(SIGNET_ROOT_SRC "${CMAKE_CURRENT_SOURCE_DIR}/src/root/main_x86_64.ldn")

    # Stage arch-specific `signet/lib` root pointing `sel4` to `lib/sel4_x86_64`
    set(SIGNET_LIB_ROOT "${CMAKE_CURRENT_BINARY_DIR}/lib_root")
    file(MAKE_DIRECTORY "${SIGNET_LIB_ROOT}")
    execute_process(COMMAND ln -sfn "${CMAKE_CURRENT_SOURCE_DIR}/lib/sel4_x86_64" "${SIGNET_LIB_ROOT}/sel4")
    execute_process(COMMAND ln -sfn "${CMAKE_CURRENT_SOURCE_DIR}/lib/ipc" "${SIGNET_LIB_ROOT}/ipc")
    execute_process(COMMAND ln -sfn "${CMAKE_CURRENT_SOURCE_DIR}/lib/tar" "${SIGNET_LIB_ROOT}/tar")
    execute_process(COMMAND ln -sfn "${CMAKE_CURRENT_SOURCE_DIR}/lib/sring" "${SIGNET_LIB_ROOT}/sring")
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
    set(SIGNET_CRT0 "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/crt0_aarch64.S")
    set(SIGNET_ROOT_SRC "${CMAKE_CURRENT_SOURCE_DIR}/src/root/main.ldn")
    set(SIGNET_LIB_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/lib")
endif()

include(application_settings)

add_subdirectory("${KERNEL_PATH}" seL4)
add_subdirectory("${KERNEL_PATH}/libsel4" libsel4)
if(NOT SIGNET_ARCH STREQUAL "x86_64")
    add_subdirectory("${CMAKE_CURRENT_SOURCE_DIR}/third_party/util_libs/libcpio" libcpio)
    add_subdirectory("${ELF_LOADER_PATH}" elfloader-tool)
endif()

file(GLOB_RECURSE SIGNET_LIB_SOURCES "${CMAKE_CURRENT_SOURCE_DIR}/lib/*.ldn")

set(CRT0_O "${CMAKE_CURRENT_BINARY_DIR}/crt0.o")
add_custom_command(
    OUTPUT "${CRT0_O}"
    COMMAND ${SIGNET_CC} -c "${SIGNET_CRT0}" -o "${CRT0_O}"
    DEPENDS "${SIGNET_CRT0}"
    COMMENT "Assembling Signet crt0 (${SIGNET_ARCH})"
)

set(ARCH_EXTRA_OBJS "")
set(ROOT_EXTRA_OBJS "")
if(SIGNET_ARCH STREQUAL "x86_64")
    set(SYSCALL_X64_O "${CMAKE_CURRENT_BINARY_DIR}/syscall_x86_64.o")
    add_custom_command(
        OUTPUT "${SYSCALL_X64_O}"
        COMMAND ${SIGNET_CC} -c "${CMAKE_CURRENT_SOURCE_DIR}/lib/sel4_x86_64/syscall_x86_64.S" -o "${SYSCALL_X64_O}"
        DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/lib/sel4_x86_64/syscall_x86_64.S"
        COMMENT "Assembling x86_64 seL4 syscall trampolines"
    )
    set(ROOT_CRT0_X64_O "${CMAKE_CURRENT_BINARY_DIR}/crt0_root_x86_64.o")
    add_custom_command(
        OUTPUT "${ROOT_CRT0_X64_O}"
        COMMAND ${SIGNET_CC} -c "${CMAKE_CURRENT_SOURCE_DIR}/src/root/crt0_root_x86_64.S" -o "${ROOT_CRT0_X64_O}"
        DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/src/root/crt0_root_x86_64.S"
        COMMENT "Assembling x86_64 root task crt0"
    )
    set(ARCH_EXTRA_OBJS "${SYSCALL_X64_O}")
    set(ROOT_EXTRA_OBJS "${ROOT_CRT0_X64_O}")
endif()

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
                "${CRT0_O}" ${ARCH_EXTRA_OBJS} "${APP_ASM}" "${CAPS_O}" -o "${APP_ELF}"
        DEPENDS "${CRT0_O}" ${ARCH_EXTRA_OBJS} "${APP_ASM}" "${CAPS_O}" "${CMAKE_CURRENT_SOURCE_DIR}/src/apps/user.ld"
        COMMENT "Linking Signet binary ${NAME}.elf (${SIGNET_ARCH})"
    )
endfunction()

if(SIGNET_ARCH STREQUAL "x86_64")
    add_signet_app(uartd_x86_64 "${CMAKE_CURRENT_SOURCE_DIR}/src/drivers/uartd")
    add_signet_app(hello "${CMAKE_CURRENT_SOURCE_DIR}/src/apps")
    add_signet_app(edit  "${CMAKE_CURRENT_SOURCE_DIR}/src/apps")
    add_signet_app(shell "${CMAKE_CURRENT_SOURCE_DIR}/src/apps")
    set(INITRD_FILES uartd_x86_64.elf hello.elf edit.elf shell.elf)
    set(INITRD_DEPS
        "${CMAKE_CURRENT_BINARY_DIR}/uartd_x86_64.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/hello.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/edit.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/shell.elf"
    )
else()
    add_signet_app(uartd  "${CMAKE_CURRENT_SOURCE_DIR}/src/drivers/uartd")
    add_signet_app(blkd   "${CMAKE_CURRENT_SOURCE_DIR}/src/drivers/blkd")
    add_signet_app(ninepd "${CMAKE_CURRENT_SOURCE_DIR}/src/drivers/ninepd")
    add_signet_app(vfsd   "${CMAKE_CURRENT_SOURCE_DIR}/src/services/vfsd")
    add_signet_app(hello  "${CMAKE_CURRENT_SOURCE_DIR}/src/apps")
    add_signet_app(edit   "${CMAKE_CURRENT_SOURCE_DIR}/src/apps")
    add_signet_app(shell  "${CMAKE_CURRENT_SOURCE_DIR}/src/apps")
    set(INITRD_FILES uartd.elf blkd.elf ninepd.elf vfsd.elf hello.elf edit.elf shell.elf)
    set(INITRD_DEPS
        "${CMAKE_CURRENT_BINARY_DIR}/uartd.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/blkd.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/ninepd.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/vfsd.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/hello.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/edit.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/shell.elf"
    )
endif()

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
            --emit=asm "${SIGNET_ROOT_SRC}" -o "${ROOT_ASM}"
    DEPENDS "${SIGNET_ROOT_SRC}" ${SIGNET_LIB_SOURCES}
    COMMENT "Compiling Signet root task (${SIGNET_ARCH})"
)

add_executable(landin_root
    "${ROOT_ASM}"
    "${INITRD_OBJ}"
    ${ARCH_EXTRA_OBJS}
    ${ROOT_EXTRA_OBJS}
)
set_target_properties(landin_root PROPERTIES
    LINKER_LANGUAGE C
    LINK_FLAGS "-nostdlib -nostartfiles -static -Wl,-e,_sel4_start -T ${CMAKE_CURRENT_SOURCE_DIR}/src/root/linker.ld"
)

include(rootserver)
DeclareRootserver(landin_root)
