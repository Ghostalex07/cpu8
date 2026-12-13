# CPU8 architecture

## Overview

CPU8 is an educational **8-bit** CPU with a **von Neumann** architecture (unified memory for code and data). 8-bit address and data buses → **256 bytes** of addressable RAM.

Paths such as `rtl/...`, `docs/...` and `fpga/...` are relative to `cpu8/`;
this document lives at the repository root.

- **Instruction words**: variable (1, 2 or 3 bytes)
- **Registers**: A, B, C, D (GPR), PC, SP, IR, operand, flags (Z, C, N, V), register I (IRQ)
- **ALU**: combinational, with ADD/SUB/AND/OR/XOR/CMP/SHL/SHR operations, the immediate variants ADDI/SUBI/CMPI and MUL/DIV
- **Control**: synchronous FSM with 9 states (`FETCH`, `OPR`, `OPR2`, `EXEC`, `EXEC2`, `IN`, `IRQ`, `HLT`, `DMA_WAIT`)
- **Stack**: LIFO growing towards lower addresses (see `docs/ISA.md`)
- **Interrupts**: configurable IRQ vector (`IRQ_VECTOR`), handled once per IRQ cycle; `RETI` restores the saved arithmetic flags (flag `I` stays cleared)
- **FPGA support**: iCEstick/iCE40HX1K (see `fpga/top.v`); the design **fits** using 1 BRAM for the full 256-byte memory and 1273/1280 logic cells, closing timing at 26.01 MHz with nextpnr constrained to 16 MHz (the board runs at 12 MHz) using the YoWASP toolchain (yosys 0.69 / nextpnr 0.11; the distro nextpnr 0.6 does not close timing). CI enforces the area/timing budget (`tools/fpga_report.py`).

## Datapath

The datapath lives mainly in `rtl/cpu.v`. Key elements:

- **PC** (`rtl/pc.v`): synchronous program counter. Supports `reset`, `inc`, `load`. It is loaded with the jump/RET/IRQ address.
- **Regfile** (`rtl/regfile.v`): bank with 4 registers A,B,C,D. 2 combinational read ports, **2** synchronous write ports with `we`/`we2` (the second one is used by `SWAP rd,rs` to write both registers in the same cycle), plus direct `reg_a`..`reg_c` taps that feed the DMA engine's implicit operands.
- **ALU** (`rtl/alu.v`): combinational arithmetic-logic unit. Produces the result and the `Z`, `C`, `N`, `V` flags. It has a `cin` input (the carry/borrow for `ADC`/`SBC` and the bit rotated in by `ROL`/`ROR`, wired to flag `C`, or to the low-byte carry `c16` while executing the high byte of `ADCW`/`SUBW`).
- **RAM** (`rtl/ram.v`): 256x8 memory. **Synchronous** write with `we` and read **registered on the falling edge** (`mem[addr] → rdata`). Because the data is available mid-cycle, the datapath (which registers on `posedge`) sees it in the same cycle, while the memory can be mapped to **BRAM** (SB_RAM40_4K) instead of distributed logic. Supports `$readmemh` in simulation and initialization for FPGA synthesis.
- **Internal registers**: `IR` (instruction register), `operand` (auxiliary byte for 2-byte instructions), `xop` (byte 2 of a prefixed `0xFA` instruction, i.e. the extended opcode + register indices), `c16`/`z16` (carry/zero captured from the low byte of the 16-bit pair operations), `flags` (Z,C,N,V), `SP` (stack pointer), `OUT` (output to LEDs/monitor; the CPU also exposes `out_port`, `in_data` and `in_port` for 4 selectable I/O ports). On the iCEstick, `in_data` is the port mux in `fpga/top.v`: port 0 reads the eight data pins of the Pmod connector (internal pull-ups, synchronized to the clock), port 1 the last UART byte received, port 2 the timer pending bit and port 3 the console status (bit 4 = watchdog timeout). The top also drives the LEDs from port 0, the UART (pins 8/9), the timer and watchdog interrupts. Two additional standalone peripheral modules are provided and verified in `rtl/`: `spi_master.v` (SPI mode 0, MSB-first, 8-bit, parameter `DIV`) and `watchdog.v` (programmable watchdog with millisecond period).
- **Buses**: `addr`, `data_in`, `data_out`, control signals from `control.v`.
- **DMA engine** (`rtl/dma.v`): standalone block-copy engine driven by the `DMA`
  instruction (`0xFB`). It takes `A` (source), `B` (destination) and `C` (count)
  from the register-file taps and owns the RAM bus while active (`cpu.v`
  multiplexes address/write-data/write-enable with `dma_busy`). Two cycles per
  byte: read setup and write commit. Copies use `memmove` semantics — the engine
  walks downwards when the destination overlaps the forward source window —
  and a zero count acknowledges immediately, so the CPU never stalls forever.

## Control unit (FSM)

`rtl/control.v` implements a synchronous finite state machine with clock `clk` and `reset`.

**States:**

| State | Name | Description |
|---|---|---|
| `0` | `FETCH` | Read the instruction from `ram[PC]` → load `IR`. Increment `PC`. Decide the length from the fetched byte: 1 byte → `EXEC`, 2 bytes → `OPR`. If `I=1` and `irq=1`, go to `IRQ`. |
| `1` | `OPR` | Read the operand from `ram[PC]` → load `operand`. Increment `PC`. Move to `EXEC`. For a prefixed (`0xFA`) instruction this byte is the extended opcode → load `xop`; if its sub-operation is `LDW`/`STW` (7/8) go to `OPR2`, otherwise to `EXEC`. |
| `5` | `OPR2` | Read the 3rd byte (the displacement of `LDW`/`STW`, or the immediate of `ANDI`/`ORI`/`XORI`) from `ram[PC]` → load `operand`. Increment `PC`. Move to `EXEC`. |
| `2` | `EXEC` | Execute the operation according to the decode (move data, ALU, branches, stack, I/O). Update flags/registers/RAM as appropriate. For prefixed instructions the sub-operation `xop[7:4]` selects the operation and `xop[3:2]`/`xop[1:0]` are the `rd`/`rs` indices. For `ADCW`/`SUBW` (xop C/D) the FSM then moves to `EXEC2`; for `IN` it moves to `IN`. |
| `6` | `EXEC2` | Second execute cycle. For `ADCW`/`SUBW` it computes the **high byte** of a 16-bit pair (`pair16_hi` selects the high registers, `alu_cin` comes from `c16`, inverted for the `SUBW` borrow, and the 16-bit flags merge with `Z = z16 & alu_z`). For `DJNZ` it branches on the Z flag written by the decrement in `EXEC`. Return to `FETCH`. |
| `7` | `IN` | Wait state for `IN`: `in_port` was already driven in `OPR`/`EXEC`, and `in_data` is captured and written to `rd` here. The wait gives an external peripheral (and the two-FF synchronizer in `fpga/top.v`) time to settle before the sample. Return to `FETCH`. |
| `8` | `DMA_WAIT` | The `dma` module owns the RAM bus and copies one byte every two cycles. The CPU stalls here (no fetch, no register/RAM writes, interrupts deferred) until `dma_done`, then returns to `FETCH`. |
| `3` | `IRQ` | Handle the interrupt: save PC on the stack (PUSH), clear `I`, jump to `IRQ_VECTOR`. Return to FETCH. |
| `4` | `HLT` | Halted state. The CPU stays in HLT until `reset`. |

> The instruction length is decided inside `FETCH` itself with `fetched`
> (the byte just read from `RAM[PC]`), so there is no separate `DECODE` state.
> `fetched` only feeds the (registered) state transition, never `ram_addr`, so no
> combinational control↔RAM loop is formed.


**Priorities** (implicit in the FSM):
- `reset` forces the initial states
- If `irq` is active **and** it is not already being handled, transition to `IRQ` (after completing the appropriate cycle per the design)
- `HLT` stops the CPU (stays in `HLT` until `reset`)

## Typical instruction flow

1. **FETCH**: `IR = RAM[PC]; PC = PC+1`; decide the length (1 byte → `EXEC`, 2 bytes → `OPR`)
2. **OPR** (if 2 bytes): `operand = RAM[PC]; PC = PC+1`
   - if the instruction was the prefix `0xFA`, this byte is the extended opcode (`xop`); `LDW`/`STW` additionally go through `OPR2`
3. **OPR2** (only for a 3-byte prefixed `LDW`/`STW`): `operand = RAM[PC]; PC = PC+1`
4. **EXEC**: perform the operation, write the results, update the flags
   - for the 16-bit pair operations (`ADCW`/`SUBW`) EXEC computes the **low byte**
     and the FSM then moves to **EXEC2** instead of `FETCH`
   - `DJNZ` decrements `B` here and moves to **EXEC2**, where it branches on
     the Z flag just written
5. **EXEC2** (for `ADCW`/`SUBW` and `DJNZ`): compute the **high byte** of a pair
   chaining the carry/borrow of the low byte and merge the 16-bit flags, or load
   the PC for `DJNZ` when `Z == 0`
6. **IN** (only for `IN`): capture `in_data` and write `rd` after one wait cycle
7. The next cycle returns to **FETCH**

Cycle counts: **2** for 1-byte instructions (`FETCH + EXEC`), **3** for 2-byte ones
(`FETCH + OPR + EXEC`) and **4** for the 3-byte `LDW`/`STW`
(`FETCH + OPR + OPR2 + EXEC`) as well as for the pair operations `ADCW`/`SUBW`
and `DJNZ` (`FETCH + OPR + EXEC + EXEC2`); `IN` adds its `IN` wait state (3
cycles for the 1-byte form, 4 for the ported one); an interrupt costs **2**
cycles: the `FETCH` that detects it (no instruction is fetched) plus `S_IRQ`.

## ALU

Implemented in `rtl/alu.v`. Flags:

- **Z (Zero)**: result == 0
- **N (Negative)**: bit 7 of the result set (interpreted as signed)
- **C (Carry)**: carry/borrow out of the 8-bit add/subtract depending on the operation
- **V (Overflow)**: **signed** overflow (two's complement) for ADD/ADDI/SUB/SUBI/CMP/CMPI, INC/DEC, ADC/SBC and the 16-bit pairs ADCW/SUBW; NEG sets it only for `-128` (the one operand that overflows)

Supported operations: `ADD`, `SUB`, `AND`, `OR`, `XOR`, `CMP`, `SHL`, `SHR`, `MUL`, `DIV` (`MUL`/`DIV` in phase 9) and, from phase 12, `NEG`, `NOT`, `ADC`, `SBC`, `ROL`, `ROR`, `TEST` and the 16-bit pairs `ADCW`/`SUBW` (see `docs/ISA.md` §10.10). `ADC`/`SBC` share one operation selected by `sh`, and so do `ROL`/`ROR`; `ADCW`/`SUBW` reuse them too and chain the low byte's carry through `c16`; `cin` feeds the carry/borrow (or the bit rotated in).

> `CMP` is a subtraction that does not store the result (it only updates flags).
> `N` and `V` implement the signed comparisons (`JLT/JGE/JLE/JGT`).
> `NEG` sets `C=1` when the operand is `0`; `NOT` clears `C` and `V`; `ROL`/`ROR`
> put the rotated-out bit in `C`; `LDW`/`STW` only touch `C` (bit 8 of the address).
> `TEST` writes only flags (a discarded `AND`, `C`/`V` cleared); `PUSHF`/`POPF`
> push and restore the flags byte (`C,Z,N,V,I`) through the stack.

## Stack and subroutines

- **SP** points to the top of the stack. Behaviour defined in `docs/ISA.md`.
- **PUSH** writes the value at SP and then decrements SP
- **POP** increments SP and then reads the value at the new SP
- **CALL** saves the return address and jumps
- **RET** recovers the return address from the stack

See `programs/callret.asm`, `programs/stack.asm` with their `.ref`.

## Interrupts (IRQ)

- External signal `irq` raises the request
- Vector configurable by parameter: `cpu #(.IRQ_VECTOR(0x10))` (used in `irq_tb.v`)
- When handled: the current PC is saved on the stack and PC is loaded with `IRQ_VECTOR`
- The implementation avoids handling IRQs repeatedly (a single handling per event, per the `irq_tb.v` test)
- See `programs/irq.asm` and `tb/irq_tb.v`

## Assembler

`asm/assembler.py` is a **2-pass** assembler:

- **Pass 1**: collects labels/symbols
- **Pass 2**: generates bytes with the encoding from `docs/ISA.md`
- Supports mnemonics, immediates (`LDI`/`ADDI`/`SUBI`/`CMPI`), registers, direct addressing `[a]`, register-indirect `[r]`, **indexed** `[r+off]` (and the 16-bit `LDW`/`STW`), labels, `;` comments, unsigned branches and signed `Jcc` (`JLT/JGE/JLE/JGT`, `JVS/JVC/JMI/JPL`)
- Handles the prefixed (`0xFA`) extended instructions, emitting 2 bytes (`NEG`, `NOT`, `ADC`, `SBC`, `SWAP`/`XCHG`, `ROL`, `ROR`, `TEST`, `PUSHF`, `POPF`, `ADCW`, `SUBW`, `RETI`) or 3 (`LDW`/`STW`)
- Evaluates `term +/- term` expressions (numbers, labels or `.equ` constants) in immediates, addresses and `.org`; `.equ` accepts 16-bit values and every 8-bit use is range-checked; `.nostack` allows an image to use the stack area when the program never touches the stack
- Generates `.hex` with hexadecimal bytes (one instruction per line or sequence)

## Verification

- **Modules**: `alu_tb.v`, `pc_tb.v`, `ram_tb.v`, `regfile_tb.v`, `flag_i_tb.v`, `cpu_directed_tb.v`, `top_tb.v`, `top_in_tb.v`, `top_pmod_tb.v` (includes exhaustive sweeps in the ALU)
- **Programs**: each `programs/*.asm` is assembled, simulated with `cpu_tb.v` and its `OUT` is compared with `programs/*.ref`
- **IRQ**: `irq_tb.v` verifies correct handling and `RETI` (which restores the
  `C,Z,N,V` flags saved when the interrupt was taken)
- **Formal**: `make formal` runs SymbiYosys (`formal/*.sby`): the ALU is proven
  equivalent to a reference model for all operations and operands, the FSM is
  proven to stay within its 9 documented states, the PC/register file are
  checked against their reset, load/write and hold rules with BMC, the timer is
  proven to keep its interrupt disabled at period 0 and sticky until a write,
  and the UART transmitter is proven to idle high, accept a start only when
  idle and finish every frame within ten bit periods
- **Verilator**: `tb/verilator/cpu_sim.v` + `sim_main.cpp` load a `.hex` and compare with the `.ref`; with `--coverage` (`make coverage`) a separate instrumented model is built and the demo runs are merged into an annotated report
- **Directed**: `cpu_directed_tb.v` covers corner cases (CALL/RET, stack, ported I/O, etc.)
- **Assembler**: `asm/test_assembler.py` (pytest) verifies the instruction-by-instruction encoding; `asm/test_isa_table.py` checks that the ISA table does not drift from the assembler or the disassembler.
- **Differential**: `tools/iss.py` (reference model) is contrasted instruction by
  instruction with the RTL through `tb/cpu_dump_tb.v` (`make difftest`); the
  golden `.ref` files in `programs/` are also reproduced from the model
  (`tools/test_iss.py`). Differential fuzzing additionally covers interrupt
  handling: some of the random programs run with the `irq` signal active and the
  ISS models `S_IRQ` just like the RTL.
- **Lint / docs**: `make lint` (ruff) reviews the Python code and `make docs-check`
  verifies that `docs/OPCODES.md` is up to date with respect to `asm/isa_table.py`.

## Tools (`tools/`)

- **Disassembler** (`tools/disasm.py`): `.hex` → readable assembler listing
  (`make disasm PROG=programs/<name>`). Its output is valid assembler syntax, so
  it can be reassembled (the *round-trip* property tested in
  `tools/test_disasm.py`).
- **Trace debugger** (`tb/cpu_trace_tb.v`): runs a program and prints one line per
  retired instruction with `PC`, `IR`, `A`, `B`, `C`, `D`, `Z`, `C`, `N`, `V` and
  `SP` (`make trace PROG=programs/<name>`).
- **Interactive debugger** (`tools/debugger.py`): steps a `.asm`/`.hex` program on
  the reference model (so it needs no RTL build) with `gdb`-like commands —
  `step`/`next` (which steps *over* a `CALL`), `continue`, `break` (address or
  label), `watch` (registers, flags or a memory cell), `mem`, `disasm`, `trace`,
  `out`, `reset`, `labels`; printed addresses carry their `.asm` symbol. It also
  reports cycles: it models the 9-state FSM of `rtl/control.v`
  (`FETCH + EXEC` = 2 cycles for 1-byte instructions, `FETCH + OPR + EXEC` = 3 for
  2-byte ones, `FETCH + OPR + OPR2 + EXEC` = 4 for the 3-byte `LDW`/`STW`,
  `FETCH + OPR + EXEC + EXEC2` = 4 for the pair ops `ADCW`/`SUBW` and `DJNZ`,
  `FETCH + EXEC + IN` = 3 (4 ported) for `IN`, and
  2 cycles per interrupt serviced: the `FETCH` that detects the request
  without fetching, plus `S_IRQ`), so it can be used to measure a program's CPI. Usage: `make debug PROG=programs/<name>` or
  `python3 tools/debugger.py programs/<name>.asm`; its tests live in
  `tools/test_debugger.py` (`make pytools`).
- **Regression harness** (`tools/regress.py`): checks that (1) assembly produces
  the same bytes as the golden reference (`tools/golden/hex.sha256`), (2) each
  program's trace matches the golden one (`tools/golden/traces/*.trace`) and
  (3) 200 random programs survive the assemble→disassemble→assemble *round-trip*
  (`make regress`). Regenerate the reference with `make regress-update`.
- **Fuzz** (`tools/fuzz.py`): generator of valid random programs used by the
  harness and the tests.
- **Reference model / ISS** (`tools/iss.py`): functional simulator of the ISA in
  Python (full architectural state: registers, flags, `SP`, `PC`, RAM and I/O
  ports). It is not cycle-accurate, but it replicates the semantics of `rtl/`
  exactly. It can be used directly:
  `python3 tools/iss.py programs/countdown.hex --trace`.
- **Differential fuzzing** (`tools/difftest.py` + `tb/cpu_dump_tb.v`): runs each
  program (the `programs/*.asm` ones and random programs from `tools/fuzz.py`) on
  the RTL and on the ISS and compares the state **after every instruction** (A-D,
  Z/C/N/V, SP, PC, the `OUT` sequence and the final RAM). It is the verification
  that catches bugs the golden traces cannot see (those only prove *stability*,
  not *correctness*). Usage: `make difftest [COUNT=N] [SEED=S] [ONLYPROGS=1]`.
- **ISS tests** (`tools/test_iss.py`): directed micro-tests for the ALU/flags/
  stack/indexing/`Jcc`/ports/IRQ and contrasting the ISS with the golden `.ref`
  files (`make pytools`).
- **ISA table and opcode documentation** (`asm/isa_table.py` + `tools/gen_docs.py`):
  the table is the single source of truth for the ISA; `make docs` regenerates
  `docs/OPCODES.md` and `make docs-check` verifies it is up to date.

## References

- `docs/ISA.md` – Full specification (opcode map, modes, flags, stack, IRQ)
- `rtl/` – RTL implementation
- `tb/` – Testbenches
- `tools/` – Assembler (disassembler), trace, regression, ISS and differential fuzzing
- `programs/` – Examples with references
- `programs/README.md` – Description of the example programs
