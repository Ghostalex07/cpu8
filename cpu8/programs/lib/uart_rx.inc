; ============================================================================
;  uart_rx.inc - blocking UART receiver helper
;
;  Include it with `.include "lib/uart_rx.inc"`.  Port 1 is the UART data port
;  and port 3 is the status port (bit0 rx_ready).  It needs the FPGA top; the
;  plain CPU testbench does not model the UART.
;
;  uart_getchar: waits for a byte, returns it in A and acknowledges it
;                clobbers B
; ============================================================================

uart_getchar:
getc_wait:
        IN 3, B
        ANDI B, 0x01            ; rx_ready
        JZ getc_wait
        IN 1, A                 ; read byte and clear rx_ready
        RET
