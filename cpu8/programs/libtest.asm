; ============================================================================
;  libtest.asm - smoke test for programs/lib/mem.inc
;
;  Fills 0x80..0x83 with 0xAA, copies them to 0x90..0x93 and prints the copy
;  on port 0.  Exercised by `make progtests` (expected .ref: AA AA AA AA).
; ============================================================================

start:
        LDI A, 0xAA
        LDI B, 0x80
        LDI C, 4
        CALL memset

        LDI B, 0x90
        LDI C, 0x80
        LDI A, 4
        CALL memcpy

        LDI B, 0x90
        LDI C, 4
print:
        LD A, [B]
        OUT A
        INC B
        DEC C
        JNZ print
        HLT

        .include "lib/mem.inc"
