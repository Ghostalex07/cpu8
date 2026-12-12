; ============================================================================
;  dmatest.asm - DMA block copy smoke test
;
;  Exercises the three interesting cases of the DMA instruction:
;    1. forward copy to a non-overlapping destination,
;    2. overlapping copy with dst > src (memmove: the engine walks backwards),
;    3. zero-length transfer (must be a no-op that does not stall the CPU).
;
;  Expected output: 11 22 33 44 11 22 33 AA
; ============================================================================
        LDI A, 0x11
        ST  A, [0xA0]
        LDI A, 0x22
        ST  A, [0xA1]
        LDI A, 0x33
        ST  A, [0xA2]
        LDI A, 0x44
        ST  A, [0xA3]

; --- 1. forward copy 0xA0..0xA3 -> 0xB0..0xB3 ---
        LDI A, 0xA0      ; source
        LDI B, 0xB0      ; destination
        LDI C, 4         ; count
        DMA

        LD  A, [0xB0]
        OUT A
        LD  A, [0xB1]
        OUT A
        LD  A, [0xB2]
        OUT A
        LD  A, [0xB3]
        OUT A

; --- 2. overlapping copy 0xA0..0xA2 -> 0xA1..0xA3 (memmove) ---
        LDI A, 0xA0
        LDI B, 0xA1
        LDI C, 3
        DMA

        LD  A, [0xA1]
        OUT A
        LD  A, [0xA2]
        OUT A
        LD  A, [0xA3]
        OUT A

; --- 3. zero length: destination must keep its old value ---
        LDI A, 0xAA
        ST  A, [0xC0]
        LDI A, 0xA0
        LDI B, 0xC0
        LDI C, 0
        DMA
        LD  A, [0xC0]
        OUT A
        HLT
