; strtest.asm - exercises the string library and the port-0 console helpers.
;
; Prints a message, then its length as two hex digits.  Everything goes to
; output port 0, so the halt-based regression can compare the bytes and the
; same program also runs in the IDE without a UART model.
        LDI B, msg
        CALL puts0
        LDI B, msg
        CALL strlen
        CALL puthex0
        CALL putcrlf0
        HLT

msg:    .db "cpu8 lib ok\r\n", 0

.include "lib/console0.inc"
.include "lib/string.inc"
