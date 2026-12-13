; ============================================================================
;  hello.asm - serial hello world, loadable with the monitor loader
;
;  Assemble it with `.org 0x00B0`, load it with
;
;      make console ARGS="load programs/hello.hex --origin 0xB0 --verify"
;      make console ARGS="run --origin 0xB0"
;
;  and it prints `Hello from cpu8!` followed by CRLF before halting.  It uses
;  the blocking transmitter helper in programs/lib/uart_tx.inc.
; ============================================================================
        .org 0x00B0

start:
        LDI B, message
print:
        LD A, [B]
        JZ done
        CALL uart_putchar
        INC B
        JMP print
done:
        HLT

message:
        .db "Hello from cpu8!\r\n", 0

        .include "lib/uart_tx.inc"
