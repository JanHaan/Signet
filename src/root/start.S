.section .text._start, "ax"
.global _start
.global _sel4_start
.type _start, %function
.type _sel4_start, %function
_sel4_start:
_start:
    // Save seL4_BootInfo* passed in x0
    mov x19, x0

    // Set up 64 KiB initial stack
    adrp x1, _stack_top
    add  x1, x1, :lo12:_stack_top
    mov  sp, x1

    // Zero .bss
    adrp x2, __bss_start
    add  x2, x2, :lo12:__bss_start
    adrp x3, __bss_end
    add  x3, x3, :lo12:__bss_end
1:
    cmp  x2, x3
    b.hs 2f
    str  xzr, [x2], #8
    b    1b
2:
    // Call Landin entry point: root_main(bootinfo: u64)
    mov  x0, x19
    bl   landin_root_main

    // Halt if root_main ever returns
3:
    wfi
    b    3b

.section .bss.stack, "aw", %nobits
.align 16
_stack_bottom:
    .space 65536
_stack_top:
