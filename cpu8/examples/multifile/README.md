# Multi-file example

Two source modules linked at source level by `tools/link.py`:

- `main.asm` sets `A=6`, `B=7`, calls `add`, prints the result and halts.
- `math.asm` defines `add` (`A = A + B`) and returns.

```bash
make        # build/app.hex + build/app.map
make run    # reference simulator prints 7 instructions; OUT = 0D/0
```

The linker concatenates the modules before assembling, so labels are global
and cross-module `CALL`s resolve. Each module keeps its own `.org` and
`.include` paths; see `docs/TUTORIAL.md` and `docs/TOOLING.md`.
