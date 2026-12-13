; mathtest.asm - exercises the math library with deterministic output.
;
; 7 * 6 = 0x002A, then 100 / 7 = 14 remainder 2.
        LDI A, 7
        LDI B, 6
        CALL mul8
        CALL puthex16_0
        CALL putcrlf0

        LDI A, 100
        LDI B, 7
        CALL div8
        MOV C, B
        CALL puthex0
        LDI A, 0x20
        OUT 0, A
        MOV A, C
        CALL puthex0
        CALL putcrlf0
        HLT

.include "lib/console0.inc"
.include "lib/math.inc"
