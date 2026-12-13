; ============================================================================
;  uart_tx.inc - blocking UART transmitter helper
;
;  Include it with `.include "lib/uart_tx.inc"`.  Port 1 is the UART data port
;  and port 3 is the status port (bit1 tx_busy).  It needs the FPGA top; the
;  plain CPU testbench does not model the UART.
;
;  uart_putchar: A = byte, waits for an idle transmitter, sends it
;                clobbers B, preserves A
; ============================================================================

uart_putchar:
        PUSH B
putc_wait:
        IN 3, B
        ANDI B, 0x02            ; tx_busy
        JNZ putc_wait
        OUT 1, A
        POP B
        RET
