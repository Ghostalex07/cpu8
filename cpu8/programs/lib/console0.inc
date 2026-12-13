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

hex0_digits:
        .db "0123456789ABCDEF", 0
