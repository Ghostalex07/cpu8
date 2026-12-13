; djnztest.asm — DJNZ compact counted loop
;
; B counts down from 5; each iteration prints B and DJNZ branches while the
; new value is non-zero.  Expected output: 05 04 03 02 01.

        LDI B, 5
loop:   OUT B
        DJNZ loop
        HLT
