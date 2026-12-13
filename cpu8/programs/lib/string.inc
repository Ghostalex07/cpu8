; string.inc - NUL-terminated string helpers for cpu8.
;
; Conventions (all routines return with RET):
;   strlen  B = string            -> A = length, B points at the NUL
;   strcpy  B = destination, C = source
;   strcmp  B = first, C = second -> A = 0 if equal, 1 otherwise
;
; These routines clobber A, B and C; save what you need before calling them.

strlen:
        LDI A, 0
strlen_loop:
        LD C, [B]
        CMPI C, 0
        JZ strlen_done
        INC A
        INC B
        JMP strlen_loop
strlen_done:
        RET

strcpy:
strcpy_loop:
        LD A, [C]
        ST A, [B]
        CMPI A, 0
        JZ strcpy_done
        INC B
        INC C
        JMP strcpy_loop
strcpy_done:
        RET

strcmp:
strcmp_loop:
        LD A, [B]
        LD D, [C]
        CMP A, D
        JNZ strcmp_different
        CMPI A, 0
        JZ strcmp_equal
        INC B
        INC C
        JMP strcmp_loop
strcmp_different:
        LDI A, 1
        RET
strcmp_equal:
        LDI A, 0
        RET
