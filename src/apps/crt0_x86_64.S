.section .text._start, "ax"
.global _start
.type _start, @function
_start:
    call app_main
1:
    pause
    jmp 1b

.section .note.GNU-stack,"",@progbits
