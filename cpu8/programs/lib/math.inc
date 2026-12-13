; math.inc - small 8-bit arithmetic helpers.
;
;   mul8   A * B -> A = low byte, B = high byte (clobbers C, D)
;   div8   A / B -> A = quotient, B = remainder (clobbers C, D)
;          division by zero returns A = 0xFF, B = 0x00
;   delay  B = outer count, C = inner count (clobbers B, C)
;
; All routines return with RET and preserve the stack.

mul8:
        MOV C, A
        LDI A, 0
        LDI D, 0
        CMPI B, 0
        JZ mul8_done
mul8_loop:
        ADD A, C
        JNC mul8_skip
        INC D
mul8_skip:
        DJNZ mul8_loop
mul8_done:
        MOV B, D
        RET

div8:
        CMPI B, 0
        JZ div8_zero
        MOV C, A
        LDI A, 0
div8_loop:
        CMP C, B
        JC div8_sub
        JMP div8_done
div8_sub:
        SUB C, B
        INC A
        JMP div8_loop
div8_done:
        MOV B, C
        RET
div8_zero:
        LDI A, 0xFF
        LDI B, 0x00
        RET

delay:
delay_outer:
        MOV D, C
delay_inner:
        DEC D
        JNZ delay_inner
        DEC B
        JNZ delay_outer
        RET
