.section .text._start, "ax"
.global _start
.type _start, %function
_start:
    bl app_main
1:
    b 1b
