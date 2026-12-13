# Tooling

The Python tools only need the standard library; `make check` runs their tests
with pytest.

## Cycle benchmark

```bash
make bench
make bench ARGS="primes sort"
```

Runs the same control-FSM cycle model as `tools/debugger.py` over every demo
that halts and prints instructions, cycles and CPI. It is deterministic, so it
is a useful baseline before an ISA or FSM change. The current suite is 4 854
instructions, 12 834 cycles and CPI 2.64.

Programs that loop forever (`monitor`, `pmod`, `timer`, `uart_echo`, `hello`)
are skipped: a benchmark needs a finite instruction stream.

## Instruction profile

```bash
make profile
make profile ARGS="primes --top 12"
```

`tools/profile.py` reports the hottest program counters of each halting demo,
with instruction and cycle counts. Use it before optimising an algorithm: the
top row is usually the inner loop.

## Symbol table

The assembler can write the label table:

```bash
python3 asm/assembler.py programs/sort.asm --symbols /tmp/sort.sym
cat /tmp/sort.sym
# start=0x00
# pass=0x04
# loop=0x08
```

Format: one `NAME=0xADDR` per line, sorted by address. `-l/--listado` still
prints the address/bytes/source listing.

## Regression and coverage

```bash
make check       # lint, testbenches, programs, difftest, golden regression
make coverage    # Verilator line/branch/FSM report and gates
make formal      # SymbiYosys proofs
make fpga-repro  # rebuild and hash-check both bitstreams
```

See `docs/ARCHITECTURE.md` for the FSM and `docs/FPGA.md` for the board map.
