# Signet x86_64 seL4 Syscall Trampolines (CONFIG_SYSCALL=1, SysV AMD64 ABI).
#
# seL4 x86_64 syscall convention:
#   In:  rdx=sys, rdi=dest, rsi=info, r10=mr0, r8=mr1, r9=mr2, r15=mr3
#   Out: rdi=badge, rsi=info, r10=mr0, r8=mr1, r9=mr2, r15=mr3
#   Clobbers: rbx (used to save/restore rsp), rcx, r11.

.section .text._sel4_x64_debug_put_char, "ax"
.global _sel4_x64_debug_put_char
.type _sel4_x64_debug_put_char, @function
_sel4_x64_debug_put_char:
    pushq %rbx
    movq $-9, %rdx
    movq %rsp, %rbx
    syscall
    movq %rbx, %rsp
    popq %rbx
    ret

.section .text._sel4_x64_syscall_raw, "ax"
.global _sel4_x64_syscall_raw
.type _sel4_x64_syscall_raw, @function
_sel4_x64_syscall_raw:
    # SysV args: rdi=sys, rsi=dest, rdx=info, rcx=mr0, r8=mr1, r9=mr2,
    #            8(%rsp)=mr3, 16(%rsp)=out_buf
    pushq %rbx
    pushq %r12
    pushq %r15

    movq %rdi, %rax
    movq %rsi, %rdi
    movq %rdx, %rsi
    movq %rax, %rdx
    movq %rcx, %r10
    movq 32(%rsp), %r15
    movq 40(%rsp), %r12

    movq %rsp, %rbx
    syscall
    movq %rbx, %rsp

    movq %rdi,  0(%r12)
    movq %rsi,  8(%r12)
    movq %r10, 16(%r12)
    movq %r8,  24(%r12)
    movq %r9,  32(%r12)
    movq %r15, 40(%r12)

    popq %r15
    popq %r12
    popq %rbx
    ret

.section .note.GNU-stack,"",@progbits
