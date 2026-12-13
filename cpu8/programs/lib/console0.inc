; console0.inc - text helpers that write to output port 0.
;
; Useful for halt-based demos and the plain CPU testbench, where there is no
; UART to handshake with.  On the iCEstick port 0 is the LED/Pmod port.
;
;   puts0   B = NUL-terminated string   (clobbers A, D)
;   puthex0 A = byte                    (clobbers A, B)
;   putcrlf0                            (clobbers A)

puts0:
        MOV D, B
puts0_loop:
        LD A, [D]
        CMPI A, 0
        JZ puts0_done
        OUT 0, A
        INC D
        JMP puts0_loop
puts0_done:
        RET

puthex0:
        PUSH A
        SHR A
        SHR A
        SHR A
        SHR A
        CALL puthex0_digit
        POP A
        ANDI A, 0x0F
        CALL puthex0_digit
        RET

puthex0_digit:
        LDI B, hex0_digits
        ADD B, A
        LD A, [B]
        OUT 0, A
        RET

putcrlf0:
        LDI A, 13
        OUT 0, A
        LDI A, 10
        OUT 0, A
        RET

; Prints A as exactly three decimal digits (000..255), leading zeros included.
putdec0:
        PUSH B
        PUSH C
        LDI B, 100
        CALL putdec0_digit
        LDI B, 10
        CALL putdec0_digit
        ADDI A, 0x30
        OUT 0, A
        POP C
        POP B
        RET

putdec0_digit:
        LDI C, 0
putdec0_sub:
        CMP A, B
        JNC putdec0_print
        SUB A, B
        INC C
        JMP putdec0_sub
putdec0_print:
        MOV D, A
        MOV A, C
        ADDI A, 0x30
        OUT 0, A
        MOV A, D
        RET

; Prints A:B as four hex digits (A = low byte, B = high byte).
puthex16_0:
        PUSH A
        MOV A, B
        CALL puthex0
        POP A
        CALL puthex0
        RET

hex0_digits:
        .db "0123456789ABCDEF", 0
