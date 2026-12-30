# Signet x86_64 Root Task Entrypoint & Initrd Symbol Accessors.
#
# seL4 x86_64 enters the initial thread with `rdi = seL4_BootInfo*`.

.section .text._start, "ax"
.global _sel4_start
.type _sel4_start, @function
_sel4_start:
    movq %rdi, %r12
    leaq _stack_top(%rip), %rsp
    andq $-16, %rsp

    leaq __bss_start(%rip), %rdi
    leaq __bss_end(%rip), %rcx
    subq %rdi, %rcx
    shrq $3, %rcx
    xorq %rax, %rax
    rep stosq

    movq %r12, %rdi
    call landin_root_main
1:
    pause
    jmp 1b

.section .text._signet_initrd_start, "ax"
.global _signet_initrd_start
.type _signet_initrd_start, @function
_signet_initrd_start:
    leaq _binary_initrd_tar_start(%rip), %rax
    ret

.section .text._signet_initrd_end, "ax"
.global _signet_initrd_end
.type _signet_initrd_end, @function
_signet_initrd_end:
    leaq _binary_initrd_tar_end(%rip), %rax
    ret

.section .note.GNU-stack,"",@progbits
