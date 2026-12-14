# Local web IDE

`make ide` starts a small, dependency-free web IDE for cpu8. It runs only on
your machine (default `http://127.0.0.1:8000`), uses the project assembler and
the reference debugger, and needs nothing beyond the Python standard library.

```bash
cd cpu8
make ide                  # http://127.0.0.1:8000
make ide ARGS="--port 9000"
```

The server binds to `127.0.0.1` by default. There is no authentication: do not
expose it on a public interface (`--host 0.0.0.0` is possible but your choice).

## What it does

- **Edit** an assembly program in the browser, open a local `.asm` file or load
  one of the demos from the example selector; **Save .asm** downloads the
  editor contents.
- **Assemble & load** with the real `asm/assembler.py`; errors are shown with
  the assembler line message and the failing line number in the status bar.
- **Step**, **step over** a `CALL`, step ten instructions, or **run** until
  `HLT`/the instruction cap.
- **Breakpoints** by label, `L_00xx`, `0xNN`, `$NN` or decimal address, with an
  optional condition (`B == 3`, `A != 0`, ...). Running stops *before* executing
  the instruction. The source panel is clickable: click a line to toggle its
  breakpoint; the list shows address and condition.
- **Watchpoints** on a register or memory (`A`, `@0x80`) with a log of every
  change, including the old and new value.
- **Inspect** registers A–D, PC, SP, IR, flags Z/C/N/V/I, cycles, CPI, the
  output port, the symbol table, the disassembly, the call stack, the stack
  window and the full 256-byte memory.
- **UART terminal**: type bytes into the simulated input port and watch the
  program's port-1 output, so monitor/echo programs run without hardware.
- **Edit memory** by writing hex bytes at an address (useful for data tables and
  for experimenting with self-modifying code).
- **Save/load a session** as JSON (source, breakpoints and watchpoints), in
  addition to opening and saving `.asm` files.
- **History and rewind**: every step records a snapshot (registers, flags, memory
  and output); **◀ Rewind** restores the previous one, so you can back out of a
  wrong branch without resetting the program.
- **Timeline**: a slider over the recorded history; moving it calls the same
  rewind API and shows the step and cycle count at that point.
- **Guided lessons**: three checked exercises (output, `DJNZ` loop and the math
  library) with a starter program, expected output and an inline checker backed
  by `tools/tutorial.py`.
- **Reset** the simulator without reassembling.

Includes are resolved relative to `cpu8/programs`, so `lib/uart_tx.inc` and
friends work as usual. The demo is a `DJNZ` countdown that prints `5 4 3 2 1`
and then `A` on the output port.

## API

The page is a thin client over JSON endpoints:

| Method | Path | Body | Returns |
|---|---|---|---|
| `GET` | `/` | – | the HTML application |
| `GET` | `/api/state` | – | current debugger state |
| `POST` | `/api/load` | `{"source": "..."}` | assemble and reset |
| `POST` | `/api/step` | `{"steps": 1, "over": false}` | execute up to N instructions |
| `POST` | `/api/run` | `{"steps": 100000}` | execute until `HLT`, a breakpoint or the cap |
| `POST` | `/api/reset` | `{}` | reset the current image |
| `POST` | `/api/breakpoint` | `{"target": "loop", "condition": "B == 3", "enabled": true}` | add/remove a breakpoint |
| `POST` | `/api/watch` | `{"target": "@0x80", "enabled": true}` | add/remove a watchpoint |
| `POST` | `/api/input` | `{"text": "H"}` | queue bytes for the simulated UART input |
| `POST` | `/api/write` | `{"address": 128, "values": [1, 2]}` | patch memory |
| `GET` | `/api/tutorial` | – | lesson list with starters and solutions |
| `POST` | `/api/tutorial/check` | `{"id": 1, "source": "..."}` | assemble, run and compare the output |
| `POST` | `/api/example` | `{"name": "countdown"}` | load a demo source |

Assembly and validation failures return HTTP 400 with
`{"ok": false, "error": "..."}`.

## Design and tests

`tools/ide.py` keeps one `Session` (source, assembled bytes, labels and a
`TrackedDebugger`) behind a lock; `ThreadingHTTPServer` serves the page and the
API. `TrackedDebugger` subclasses `tools/debugger.Debugger`, so the IDE gets the
same cycle model as `make bench`, plus a best-effort call stack: `CALL` pushes
the return address and `RET` pops it. Watchpoints reuse the debugger's target
parser and keep the last 100 changes for the UI.

`tools/test_ide.py` starts the server on an ephemeral port and exercises the
HTML page, assembling, single-stepping, running to `HLT`, conditional
breakpoints, watchpoints, the UART terminal, source-line addresses, cycles,
memory writes, step-over, reset and the assembler-error path. The suite is part
of `make pytools` and therefore of `make check`.

The debugger's cycle counts follow `tools/debugger.py` (control-FSM model), not
gate-level timing. Use `make bench`/`make profile` for batch cycle analysis and
the RTL testbenches for hardware behaviour.
