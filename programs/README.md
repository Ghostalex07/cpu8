# Example programs

Each `.asm` program is assembled to `.hex` and simulated with `cpu_tb.v`, except `pmod.asm` (an endless hardware demo tested by `tb/top_pmod_tb.v`). If a `.ref` file exists, the testbench compares the whole sequence of bytes written to `OUT`, in order, with the contents of that file, and also checks that the number of outputs is the expected one.

Reusable assembly routines live in `lib/`:

| File | Contents |
|---|---|
| `mem.inc` | `memcpy`, `memset` |
| `string.inc` | `strlen`, `strcpy`, `strcmp` |
| `uart_tx.inc` | `uart_putchar` (waits for `tx_busy`) |
| `uart_rx.inc` | `uart_getchar` (waits for `rx_ready`) |
| `stdio.inc` | `puts`, `puthex`, `putcrlf` over the UART |
| `console0.inc` | `puts0`, `puthex0`, `puthex16_0`, `putdec0`, `putcrlf0` over output port 0 (halt-based demos) |
| `math.inc` | `mul8` (A×B → A low, B high), `div8` (A÷B → A quotient, B remainder), `delay` |

Include them with `.include "lib/<name>.inc"`; the assembler resolves the path
relative to the including file.

## How to run a program

```bash
cd cpu8
make sim PROG=programs/countdown
make wave PROG=programs/countdown  # Opens GTKWave
```

## Program descriptions

| Program | Purpose | What it checks |
|---|---|---|
| `anditest.asm` | Bit-immediate instructions `ANDI`/`ORI`/`XORI` | Applies the three immediate logic operations to `A` and prints the results. |
| `callret.asm` | Calls/subroutines with `CALL`/`RET` | Correct return flow after a subroutine. |
| `countdown.asm` | Countdown loop | Conditional/unconditional branches, loops. |
| `djnztest.asm` | `DJNZ` counted loop | Decrements `B` and branches until zero, printing `5 4 3 2 1`; halt-based, compared by `make progtests`. |
| `dmatest.asm` | `DMA` block copy | Forward, overlapping (`memmove`) and zero-length transfers; checks the copied bytes and that `C=0` leaves the destination untouched. |
| `extensions.asm` | ISA extensions (Phase 8) | Immediates `ADDI`/`SUBI`/`CMPI`, indexed `LD/ST [rs+off]` (incl. negative offset) and signed (`JLT/JGE/JLE/JGT`) and status (`JVS/JVC/JMI/JPL`) branches. |
| `extensions3.asm` | Extended instructions behind the `0xFA` prefix (Phase 12) | `NEG`, `NOT`, `ADC`, `SBC`, `SWAP`/`XCHG`, `ROL`, `ROR` and 16-bit `LDW`/`STW`, including the carry/borrow and the address bit 8 going to `C`. |
| `extensions4.asm` | Rest of the `0xFA` prefix (Phase 12) | Flags-only `TEST`, `PUSHF`/`POPF` (flags byte on the stack) and the 16-bit pair ops `ADCW`/`SUBW` over `A:B` and `C:D`, including the carry/borrow chain and the 16-bit `Z`. |
| `fase4.asm` | Historical development program | Consolidated basic functional path. |
| `fibonacci.asm` | Generates a Fibonacci sequence | Arithmetic, loops, registers. |
| `incdec.asm` | `INC`/`DEC` on registers | Flags `Z,N` (INC/DEC do **not** modify `C`). |
| `indirect.asm` | Indirect addressing `[rs]` | Register-indirect load/store. |
| `irq.asm` | Hardware interrupt | IRQ handling with `IRQ_VECTOR=0x10`. Verifies it is handled **once**; the handler returns with `RETI`, which restores `C,Z,N,V`. |
| `logic.asm` | Bitwise and shift instructions | `OR`/`XOR` (Z/N from the result), `SHL`/`SHR` (the displaced bit goes to `C`) and `ROL`/`ROR` rotating **through** `C`, including the round trip `0x40 -> 0x81 -> 0x40`. |
| `monitor.asm` | iCEstick serial monitor and loader | Prints a banner, loads images with `L`, reads memory with `R`, jumps with `G`, answers `H` with a help line and echoes unknown bytes. Endless loop; covered by `tb/top_monitor_tb.v` and buildable with `make fpga FPGA_PROG=monitor`. |
| `libtest.asm` | Memory helpers from `lib/mem.inc` | Fills a block with `memset`, copies it with `memcpy` and prints the copy; halt-based, compared by `make progtests`. |
| `hello.asm` | Serial hello world for the loader | Assembled at `0x00B0`, prints `Hello from cpu8!` via `lib/uart_tx.inc`; load it with the monitor (`load --origin 0xB0 --verify`) and run it with `G`. |
| `strtest.asm` | String library smoke test | Prints a message and its length (`0D`) to port 0 using `lib/string.inc` and `lib/console0.inc`; halt-based, compared by `make progtests`. |
| `mathtest.asm` | Math library smoke test | Prints `002A` for 7×6 and `0E 02` for 100÷7 using `lib/math.inc` and `lib/console0.inc`; halt-based, compared by `make progtests`. |
| `multiply.asm` | Multiplication by repeated addition | Algorithm with loops and an accumulator. |
| `muldiv.asm` | Hardware `MUL`/`DIV` (Phase 9) | Multiplication, overflow (`C=1`), division and division by zero (`C=1`). |
| `inout.asm` | `IN` input and port output `OUT n, rd` (Phase 9) | Reads the input port and writes to ports 0/1/2. |
| `pmod.asm` | iCEstick Pmod input demo | Endless `IN A; OUT A; JMP` loop: the low five bits of the Pmod byte appear on the LEDs. It never halts, so it is excluded from the halt-based harness and tested by `tb/top_pmod_tb.v`; `make fpga FPGA_PROG=pmod` builds its bitstream. |
| `uart_echo.asm` | iCEstick UART console demo | Prints `CPU8` over the serial port and echoes every received byte back to the host and to the LEDs. Endless loop; build with `make fpga FPGA_PROG=uart_echo`. |
| `timer.asm` | iCEstick programmable timer demo | Counts up on the LEDs roughly 20 times per second, driven by the timer interrupt. Endless loop; build with `make fpga FPGA_PROG=timer`. |
| `euclid.asm` | Greatest common divisor (Euclid's algorithm) | GCD of (144,60) as the remainder `a − (a/b)·b` using hardware `DIV`/`MUL`. |
| `factorial.asm` | Iterative factorial (5! = 120) | Loop with `MUL` and `DEC`; stops when `B` reaches 0. |
| `primes.asm` | Primes below 32 (trial division) | Nested loops + RAM cells; uses `DIV`/`MUL` for the remainder. |
| `sort.asm` | Sorts an array with bubble sort | `.db` directive for the data and indexed `[B+off]`; sorts in place. |
| `stack.asm` | `PUSH`/`POP` + `RET` operations | Correct stack use and address recovery. |
| `reserved.asm` | Reserved encodings are no-ops | Executes a reserved `OUT` sub-operation (`0xE2`) and `DI`, showing that unknown encodings decode as backward-compatible no-ops and covering the decoder's defensive `default:` branches. |

## Associated files

- `.asm` – Assembler source code
- `.hex` – Machine code generated by `asm/assembler.py`
- `.ref` – Expected `OUT` byte sequence: the values written to `OUT` during the simulation, in order, one per line (hex bytes)

## Assembling everything manually

```bash
for f in programs/*.asm; do
  python3 asm/assembler.py "$f" -o "${f%.asm}.hex"
done
```

## Notes

- `cpu_tb.v` stops the simulation when it reaches `HLT` or after a reasonable number of cycles.
- `pmod.asm` is the exception: it loops forever on purpose, so `cpu_tb.v`, the
  program regression and the differential fuzzer skip it. `tb/top_pmod_tb.v`
  loads its `.hex` and checks several Pmod values against the top-level LEDs.
- Every byte written to `OUT` during the simulation is compared, in order, with its line in `.ref` (one byte per line); the testbench also fails if the number of outputs differs, so a missing or an extra byte is an error.

A normal example only needs its `.asm` (and `.ref`); the endless `pmod.asm` demo
is the exception and is wired into the module test and FPGA targets.
