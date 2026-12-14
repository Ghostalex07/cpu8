# Tutorial: from zero to a running program

This walkthrough takes a fresh checkout to a simulated program, the web IDE,
a linked multi-file project, the serial monitor and (optionally) an iCEstick
bitstream. Commands are run from the repository root unless stated otherwise.

## 1. Install the basics

You need Python 3.10+, a C++ compiler, `iverilog` and `verilator` for the RTL
tests. Optional tools unlock the rest:

| Tool | Used by |
|---|---|
| `yosys`, `nextpnr-ice40`, `icepack`, `iceprog` | `make fpga`, `make flash` |
| Verible | `make fmt`, `make fmt-check` |
| SymbiYosys + z3 | `make formal` |
| `ruff` | `make lint` |

On Debian/Ubuntu:

```bash
sudo apt install iverilog verilator yosys nextpnr-ice40 fpga-icestorm
python3 -m venv .venv
. .venv/bin/activate
pip install pytest ruff
```

The project itself has no Python runtime dependencies.

## 2. Run the test battery

```bash
cd cpu8
make check          # lint, modules, demo programs, Verilator, pytest, diff fuzz
make coverage       # Verilator coverage report
make formal         # SymbiYosys proofs (needs z3)
```

`make check` is the same job CI runs in the `test` matrix. The demo programs
include a DJNZ countdown, DMA copies, UART echo, the timer demo and the serial
monitor.

## 3. Assemble and simulate a program

```bash
make asm PROG=programs/countdown
make sim PROG=programs/countdown
```

`make sim` assembles, runs the RTL testbench and compares the output with
`programs/countdown.ref`. For the reference model alone:

```bash
python3 tools/iss.py programs/countdown.hex
python3 tools/disasm.py programs/countdown.hex
```

A minimal source file looks like this:

```asm
        LDI B, 3
loop:   OUT B
        DJNZ loop
        HLT
```

## 4. Use the web IDE

```bash
make ide            # http://127.0.0.1:8000
```

Edit, assemble and step. Useful details:

- **Breakpoints**: type a label (`loop`), `L_0002`, `0x02` or `$02`.
- **Step over** executes a whole `CALL`/`RET`.
- The state panel shows cycles and CPI from `tools/debugger.py`.
- The **timeline** slider walks back through the recorded history and shows the
  step and cycle count at each point.
- **Guided lesson** loads a starter program, checks your answer against the
  expected output and reports what the program actually printed.
- **Memory** edits are volatile; **Reset** restores the assembled image.
- The API is documented in [`IDE.md`](IDE.md).

### Guided lessons

The IDE includes three checked lessons (output, counted loop and the math
library). Pick one under **Guided lesson**, press **Load starter**, edit the
program and press **Check answer**. The same lessons run from the terminal:

```bash
make tutorial                 # list
make tutorial ARGS="show 2"
make tutorial ARGS="solution 2"
make tutorial ARGS="check 2 myloop.asm"
```

## 5. Split a program into modules

`tools/link.py` joins several `.asm` files before assembling, so labels are
global and cross-module calls work. See `cpu8/examples/multifile`:

```bash
cd examples/multifile
make        # build/app.hex + build/app.map
make run    # ISS: OUT = 0D/0 (6 + 7)
```

The example modules are `main.asm` and `math.asm`; `math.asm` defines `add` and
`main.asm` calls it. `.org` and `.include` still work inside each module.
This is a source-level linker, not a relocatable object linker.

## 6. Use the serial monitor and console

The monitor is a 175-byte program that speaks a small binary protocol over the
iCEstick UART (115200 8N1):

| Command | Meaning |
|---|---|
| `H` | help |
| `L origin len <bytes>` | load an image, answer `K` or `E` |
| `R origin len` | read back raw bytes |
| `G origin` | jump to a loaded program |

Loadable images live at `0xB0..0xDF`; the monitor occupies `0x00..0xAF` and the
stack starts at `0xF0`. On the host:

```bash
make console                                  # interactive monitor
make console ARGS="load programs/hello.hex --origin 0xB0 --verify"
make console ARGS="run --origin 0xB0"
make console ARGS="dump --origin 0xB0 --length 16"
```

`--verify` reads the image back with `R` and compares it byte by byte. See
[`CONSOLE.md`](CONSOLE.md) for the protocol and wiring.

## 7. Build and flash the FPGA image

```bash
make fpga                           # build/top.bin (countdown demo)
make fpga FPGA_PROG=pmod            # Pmod input demo
make flash                          # write build/top.bin with iceprog
```

The design currently uses 1273/1280 logic cells and closes at 26.01 MHz with a
16 MHz constraint, so there is very little area headroom. `make fpga-check`
fails if it no longer fits or misses timing. `make fpga-repro` also checks the
committed SHA-256 of the bitstream.

## 8. Where to go next

- [`ISA.md`](../cpu8/docs/ISA.md): instruction set and encodings.
- [`TOOLING.md`](TOOLING.md): bench, profiler, symbols and linker.
- [`CONSOLE.md`](CONSOLE.md): monitor protocol and host console.
- [`ARCHITECTURE.md`](ARCHITECTURE.md): CPU, FSM and peripherals.
- [`PACKAGING.md`](PACKAGING.md): source tarballs and reproducible builds.
