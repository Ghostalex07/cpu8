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
is a useful baseline before an ISA or FSM change. The current suite is 5 280
instructions, 13 959 cycles and CPI 2.64.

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

## Multi-file linker

`tools/link.py` assembles several `.asm` modules as one program, so labels are
global and cross-module calls resolve:

```bash
python3 tools/link.py main.asm math.asm -o build/app.hex \
    --map build/app.map --listing build/app.lst
```

Each module keeps its own `.org` and its own `.include` paths (they are resolved
relative to the module file); duplicate labels are an error. This is a
source-level linker, not a relocatable object format. A complete example lives
in `cpu8/examples/multifile`.

Modules can declare a small interface. When any `.global`/`.extern` directive is
present the linker checks it before/after assembly:

```asm
; main.asm
.extern add
        CALL add

; math.asm
.global add
add:    ADD A, B
        RET
```

- `.extern name` must be exported by exactly one module.
- `.global name` must be defined by that module and may be exported only once.
- Both accept comma- or space-separated lists.

Without these directives every label stays global, preserving the original
behaviour.

## Invariant fuzzing

`make fuzz` generates random `HLT`-terminated programs and checks that the ISS is
deterministic (same trace and output with the same simulated input), that
registers/memory stay in range, that flags are boolean and that every OUT byte
and port is valid:

```bash
make fuzz
python3 tools/fuzziss.py --cases 500 --seed 7
```

It complements `make difftest`: difftest compares RTL and ISS on realistic
programs, while the fuzzer looks for broken invariants in the ISS itself.

## Regression and coverage

```bash
make check       # lint, testbenches, programs, difftest, golden regression
make coverage    # Verilator line/branch/FSM report and gates
make formal      # SymbiYosys proofs
make fpga-repro  # rebuild and hash-check both bitstreams
```

See `docs/ARCHITECTURE.md` for the FSM and `docs/FPGA.md` for the board map.

## Conditional assembly

The assembler accepts `.if`, `.ifdef`, `.ifndef`, `.else` and `.endif`, plus
`.rept N` / `.endr`. Conditions see constants and labels defined earlier and
support a literal, `!name`, `name == value` and `name != value`:

```asm
.equ DEBUG, 0
.if DEBUG
        LDI A, 1
.else
        LDI A, 2
.endif
```

Use `.rept` for small tables or unrolled sequences; labels inside the repeated
block are emitted once per repetition, so keep them unique or avoid them.

## One-command verification

`make verify` runs the local battery end to end: `make check`, `make coverage`,
`make formal` and `make fpga-repro`. Use the individual targets while iterating.
