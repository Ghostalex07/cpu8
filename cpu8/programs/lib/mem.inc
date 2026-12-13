; ============================================================================
;  mem.inc - small memory helpers for cpu8 assembly programs
;
;  Include it with `.include "lib/mem.inc"` and call the routines.  Both
;  routines expect a non-zero length; a zero length underflows the counter.
;
;  memcpy: B = destination, C = source, A = length
;          copies forward, one byte per iteration
;          clobbers A, B, C and D
;
;  memset: B = destination, A = fill byte, C = length
;          clobbers B and C (A is preserved)
; ============================================================================

memcpy:
        LD D, [C]
        ST D, [B]
        INC B
        INC C
        DEC A
        JNZ memcpy
        RET

memset:
        ST A, [B]
        INC B
        DEC C
        JNZ memset
        RET
