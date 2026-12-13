; ============================================================================
;  monitor.asm - Serial monitor and program loader (UART console)
;
;  Prints a banner and provides a tiny binary protocol over the UART:
;    H                     -> help text
;    L origin len <bytes>  -> write len bytes at origin, replies K or E
;    R origin len          -> send len bytes from origin (no terminator)
;    G origin              -> jump to origin (a loaded program)
;  Any other byte is echoed back.
;
;  Loaded images must live in 0xB0..0xDF: the monitor and its strings occupy
;  0x00..0xAF, and the hardware stack starts at SP = 0xF0 and grows down, so
;  0xE0..0xEF are kept free for the monitor's calls and the loaded program.
;  The host console (tools/console.py) speaks this protocol.
;
;  I/O map (docs/ISA.md §10.9):
;    port 1 OUT: send a byte on the UART
;    port 1 IN : read the received byte (clears rx_ready)
;    port 3 IN : status: bit0 rx_ready, bit1 tx_busy, bit2 overrun, bit3 rx_busy
; ============================================================================

        LDI B, banner
        CALL putstr

loop:
        CALL getchar
        CMPI A, 0x48            ; 'H'
        JZ cmd_help
        CMPI A, 0x4C            ; 'L'
        JZ cmd_load
        CMPI A, 0x52            ; 'R'
        JZ cmd_read
        CMPI A, 0x47            ; 'G'
        JZ cmd_go
        CALL putchar            ; unknown command: echo
        JMP loop

cmd_help:
        LDI B, help
        CALL putstr
        JMP loop

; ---- L origin len <bytes>: write a block, reply K on success or E on error.
cmd_load:
        CALL getchar
        MOV B, A                ; origin
        CALL getchar
        MOV C, A                ; len
        MOV A, C
        OR A, A
        JZ cmd_error            ; len must be >= 1
        MOV A, B
        CMPI A, 0xB0
        JNC cmd_error           ; origin >= 0xB0
        MOV A, B
        ADD A, C
        JC cmd_error            ; 16-bit overflow
        CMPI A, 0xE1
        JC cmd_error            ; origin + len <= 0xE0
load_loop:
        CALL getchar
        ST A, [B]
        INC B
        DEC C
        JNZ load_loop
        LDI A, 0x4B             ; 'K'
        CALL putchar
        JMP loop

; ---- R origin len: dump len bytes from origin, high byte of the sum must fit.
cmd_read:
        CALL getchar
        MOV B, A                ; origin
        CALL getchar
        MOV C, A                ; len
        MOV A, C
        OR A, A
        JZ cmd_error            ; len must be >= 1
read_loop:
        LD A, [B]
        CALL putchar
        INC B
        DEC C
        JNZ read_loop
        JMP loop

; ---- G origin: jump to a loaded program (PUSH A; RET is an indirect jump).
cmd_go:
        CALL getchar
        CMPI A, 0xB0
        JNC cmd_error
        CMPI A, 0xE0
        JC cmd_error
        PUSH A
        RET

cmd_error:
        LDI A, 0x45             ; 'E'
        CALL putchar
        JMP loop

; ---- getchar: wait for a received byte, return it in A. Clobbers flags only.
getchar:
        IN 3, A
        ANDI A, 0x01            ; rx_ready
        JZ getchar
        IN 1, A                 ; read it (also clears rx_ready)
        RET

; ---- putchar: send A on the UART, waiting for the transmitter. Clobbers D.
putchar:
        MOV D, A
pc_wait:
        IN 3, A
        ANDI A, 0x02            ; tx_busy
        JNZ pc_wait
        MOV A, D
        OUT 1, A
        RET

; ---- putstr: send the NUL-terminated string pointed to by B. Uses A and D.
putstr:
        LD A, [B]
        OR A, A
        JZ ps_end
        CALL putchar
        INC B
        JMP putstr
ps_end:
        RET

banner: .db "cpu8\r\n", 0
help:   .db "H help L load R read G go\r\n", 0
