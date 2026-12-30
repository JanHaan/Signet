ENTRY(_start)

PHDRS {
    text PT_LOAD FLAGS(5);          /* PF_R | PF_X */
    data PT_LOAD FLAGS(6);          /* PF_R | PF_W */
    caps 0x6553474E FLAGS(4);       /* PT_SIGNET_CAPS (PF_R) */
}

SECTIONS {
    . = 0x400000;

    .text : ALIGN(4096) {
        *(.text .text.*)
    } :text

    .rodata : ALIGN(4096) {
        *(EXCLUDE_FILE(*hello_caps.o) .rodata EXCLUDE_FILE(*hello_caps.o) .rodata.*)
    } :text

    .data : ALIGN(4096) {
        *(.data .data.*)
    } :data

    .bss : ALIGN(4096) {
        *(.bss .bss.*)
        *(COMMON)
    } :data

    .signet.caps : ALIGN(8) {
        KEEP(*(.signet.caps))
        KEEP(*hello_caps.o(.rodata.landin_datum_*))
    } :caps

    /DISCARD/ : {
        *(.comment)
        *(.eh_frame)
        *(.note.*)
    }
}
