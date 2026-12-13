.extern add
; Multi-file demo: main module calls a helper defined in math.asm.
; Link with: make link
        LDI A, 6
        LDI B, 7
        CALL add
        OUT A
        HLT
