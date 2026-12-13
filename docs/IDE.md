# Local web IDE

`make ide` starts a small, dependency-free web IDE for cpu8. It runs only on
your machine (default `http://127.0.0.1:8000`), uses the project assembler and
the reference simulator (ISS), and needs nothing beyond the Python standard
library.

```bash
cd cpu8
make ide                  # http://127.0.0.1:8000
make ide ARGS="--port 9000"
```

The server binds to `127.0.0.1` by default. There is no authentication: do not
expose it on a public interface (`--host 0.0.0.0` is possible but your choice).

## What it does

- **Edit** an assembly program in the browser, or load one of the demos from
  the example selector.
- **Assemble & load** with the real `asm/assembler.py`; errors are shown with
  the assembler line message.
- **Step** one instruction at a time (or ten), or **run to `HLT`** (10 000
  instruction cap from the page).
- **Inspect** registers A–D, PC, SP, IR, flags Z/C/N/V/I, the output port,
  the assembler symbol table and the full 256-byte memory.
- **Reset** the simulator without reassembling.

Includes are resolved relative to `cpu8/programs`, so `lib/uart_tx.inc` and
friends work as usual. The demo is a `DJNZ` countdown that prints `5 4 3 2 1`
and then `A` on the output port.

## API

The page is a thin client over JSON endpoints:

| Method | Path | Body | Returns |
|---|---|---|---|
| `GET` | `/` | – | the HTML application |
| `GET` | `/api/state` | – | current simulator state |
| `POST` | `/api/load` | `{"source": "..."}` | assemble and reset |
| `POST` | `/api/step` | `{"steps": 1}` | execute up to N instructions |
| `POST` | `/api/run` | `{"steps": 10000}` | execute until `HLT` or the cap |
| `POST` | `/api/reset` | `{}` | reset the current image |

Assembly failures return HTTP 400 with `{"ok": false, "error": "..."}`.

## Design and tests

`tools/ide.py` keeps one `Session` (source, assembled bytes, labels and an
`ISS`) behind a lock; `ThreadingHTTPServer` serves the page and the API. The
state payload includes the symbol table, the listing, registers, flags, output
bytes and the whole memory, so the browser needs no other data source.

`tools/test_ide.py` starts the server on an ephemeral port and exercises the
HTML page, assembling, single-stepping, running to `HLT`, resetting, reading
memory and the assembler-error path. The suite is part of `make pytools` and
therefore of `make check`.

The IDE follows the same model as `tools/bench.py` and `tools/profile.py`: the
ISS reproduces architectural state, not RTL cycles. Use `make bench`/`make
profile` for the cycle model and the RTL testbenches for hardware behaviour.
