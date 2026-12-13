; stdio.inc - tiny UART text helpers for cpu8.
;
; Include this file after the program code (or after HLT) so its routines are
; not executed at reset.  It pulls in lib/uart_tx.inc automatically.
;
;   puts    B = NUL-terminated string      (clobbers A, B, D)
;   puthex  A = byte, prints two hex digits (clobbers A, B)
;   putcrlf prints CR LF                    (clobbers A, B)
;
; All output goes to UART port 1 at 115200 8N1 when running on the iCEstick.

.include "uart_tx.inc"

puts:
        MOV D, B
puts_loop:
        LD A, [D]
        CMPI A, 0
        JZ puts_done
        CALL uart_putchar
        INC D
        JMP puts_loop
puts_done:
        RET

puthex:
        PUSH A
        SHR A
        SHR A
        SHR A
        SHR A
        CALL puthex_digit
        POP A
        ANDI A, 0x0F
        CALL puthex_digit
        RET

puthex_digit:
        LDI B, hex_digits
        ADD B, A
        LD A, [B]
        CALL uart_putchar
        RET

putcrlf:
        LDI A, 13
        CALL uart_putchar
        LDI A, 10
        CALL uart_putchar
        RET

hex_digits:
        .db "0123456789ABCDEF", 0
