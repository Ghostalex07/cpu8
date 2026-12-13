# Documentation

Start with the [tutorial](TUTORIAL.md) if you are new; the rest are reference
pages you can read in any order.

| Document | What it covers |
|---|---|
| [TUTORIAL.md](TUTORIAL.md) | From a clean checkout to simulation, IDE, linker, console and FPGA. |
| [ISA.md](ISA.md) | Instruction set, flags, addressing modes, ports, interrupts and DMA. |
| [OPCODES.md](OPCODES.md) | Generated opcode map (do not edit by hand; run `make docs`). |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Datapath, control FSM, memory map, timing and module boundaries. |
| [IDE.md](IDE.md) | Web IDE: assembler, debugger, breakpoints, watchpoints, terminal and API. |
| [CONSOLE.md](CONSOLE.md) | Serial monitor protocol and the host-side `console.py` workflow. |
| [TOOLING.md](TOOLING.md) | Bench, profiler, symbols, linker interfaces and invariant fuzzing. |
| [FPGA.md](FPGA.md) | iCEstick pinout, peripherals, timing budget, synthesis and flashing. |
| [PACKAGING.md](PACKAGING.md) | Release assets, reproducible builds, `make dist` and toolchain pins. |
| [RELEASE.md](RELEASE.md) | Release checklist and current asset hashes. |

## Where things live

```
cpu8/
  rtl/        synthesizable CPU and peripherals
  tb/         Icarus testbenches and the Verilator harness
  formal/     SymbiYosys proofs (.sby + _fv.sv)
  asm/        assembler, ISA table and assembler tests
  tools/      ISS, debugger, IDE, linker, console, bench, profiler, fuzzer
  fpga/       top-level board wrapper, PCF and bitstream hashes
  programs/   demos and the reusable assembly library (programs/lib)
  examples/   multi-file linker example
docs/         this documentation set
```

## Common entry points

```bash
make test        # fast unit/tool tests
make check       # full local battery
make ide         # browser IDE at http://127.0.0.1:8000
make debug PROG=programs/countdown
make link ARGS="main.asm math.asm -o build/app.hex"
make fuzz        # ISS invariant fuzzing
make formal      # ten formal proofs
make fpga-repro  # rebuild and verify both bitstreams
```

If a command needs a tool that is not installed, its error message names the
package; [PACKAGING.md](PACKAGING.md) lists the pins used by CI.
