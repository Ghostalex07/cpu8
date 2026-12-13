# Serial console and loader

The iCEstick exposes the second FT2232H channel as a UART on pins 8 (TX) and 9
(RX). `programs/monitor.asm` turns it into a tiny monitor that can load and run
programs without resynthesising the FPGA.

## Wiring and terminal

```bash
make flash                 # program the monitor bitstream
make console               # raw terminal, Ctrl-] to leave
make console PORT=/dev/ttyUSB0
```

The board runs at **115200 8N1** (divisor 104 from the 12 MHz clock). The host
sets the baud rate; the FPGA does not autodetect it. After an `HLT` the CPU
stops, so power-cycle or press the reset button before loading another image.

## Memory map

| Range        | Use                                              |
|--------------|--------------------------------------------------|
| `0x00–0xAF`  | monitor code and strings                         |
| `0xB0–0xDF`  | loadable images (48 bytes)                       |
| `0xE0–0xEF`  | stack headroom                                   |
| `0xF0–0xFF`  | stack, grows down from `0xF0`                    |

Assemble a loadable image with `.org 0x00B0`. The assembler pads the `.hex`
from address 0; the host console strips that padding before loading.

## Protocol

The monitor reads one command byte and replies with raw bytes (no echo except
for unknown commands, which are echoed):

| Command | Payload                    | Reply                         |
|---------|----------------------------|-------------------------------|
| `H`     | none                       | help line                     |
| `L`     | `origin`, `len`, data      | `K` (0x4B) or `E` (0x45)      |
| `R`     | `origin`, `len`            | `len` raw bytes               |
| `G`     | `origin`                   | none; jumps to the image      |

`L` and `G` accept `0xB0..0xDF`. `R` accepts any address and wraps modulo 256;
the host console rejects reads that cross `0x100`.

## Host console

```bash
# write, then read back and compare
make console ARGS="load programs/hello.hex --origin 0xB0 --verify"

# compare memory with a file without writing it
make console ARGS="verify programs/hello.hex --origin 0xB0"

# inspect one byte and a 16-byte window
make console ARGS="peek 0xB0"
make console ARGS="dump --origin 0xB0 --length 16"

# jump to the loaded image
make console ARGS="run --origin 0xB0"
```

`load` and `verify` accept `--timeout SECONDS` (default 2 s) inherited from the
top-level parser. The console only uses the Python standard library.

## Example

`programs/hello.asm` prints `Hello from cpu8!` using the blocking transmitter
helper in `programs/lib/uart_tx.inc`:

```bash
make console ARGS="load programs/hello.hex --origin 0xB0 --verify"
make console ARGS="run --origin 0xB0"
```

`programs/libtest.asm` is a halt-based memory-helper demo that `make check`
compares against `programs/libtest.ref`.
