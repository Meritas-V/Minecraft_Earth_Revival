// first line of the program: bionic's __libc_init(raw arguments, 0, main, constructor lists) sets everything up, calls main and exits
.text
.globl _start
_start:
    mov x29, #0
    mov x30, #0
    mov x0, sp
    mov x1, #0
    adrp x2, main
    add x2, x2, :lo12:main
    adrp x3, lists
    add x3, x3, :lo12:lists
    and sp, x0, #~15
    bl __libc_init
    brk #1
.data
.balign 8
none: .quad -1, 0
.section .data.rel.ro,"aw"
.balign 8
lists: .quad none, none, none, 0
