#!/usr/bin/env python3
"""Local web IDE for cpu8.

Single-user, dependency-free development environment: edit assembly, assemble
it with the project assembler, and drive the reference simulator (ISS) with a
real debugger model.  The browser shows registers, flags, cycles, the output
port, a call-stack view, the disassembly and the full 256-byte memory.

Usage::

    make ide                 # http://127.0.0.1:8000
    python3 tools/ide.py --port 9000

The server binds to localhost by default and speaks only to the local browser;
there is no authentication and no remote execution.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from asm.assembler import AssemblerError, ensamblar  # noqa: E402
from tools.debugger import Debugger  # noqa: E402
from tools.disasm import desensamblar  # noqa: E402
from tools import tutorial  # noqa: E402

PROGRAMS = ROOT / "programs"

DEFAULT_SOURCE = """; cpu8 web IDE demo: count down from 5, then print 'A'
        LDI B, 5
loop:   OUT B
        DJNZ loop
        LDI A, 0x41
        OUT A
        HLT
"""


class TrackedDebugger(Debugger):
    """Debugger that also keeps a best-effort call stack for the UI.

    ``CALL`` pushes the return address and ``RET`` pops it, which is exactly
    how the real stack works for normal subroutines.  Computed jumps through
    ``PUSH``/``RET`` are not calls and are intentionally not tracked.
    """

    def __init__(self, *args, on_step=None, **kwargs) -> None:
        self.call_stack: list[dict] = []
        self.watch_log: list[dict] = []
        self.on_step = on_step
        super().__init__(*args, **kwargs)

    def reset(self) -> None:
        super().reset()
        self.call_stack = []
        self.watch_log = []

    def _check_watches(self) -> None:
        before = dict(self.watches)
        super()._check_watches()
        for target, value in self.watches.items():
            if before.get(target) != value:
                self.watch_log.append(
                    {
                        "target": target,
                        "old": before.get(target),
                        "new": value,
                        "pc": self.iss.PC,
                        "step": self.retired,
                    }
                )
        if len(self.watch_log) > 100:
            del self.watch_log[:-100]

    def _step_one(self) -> None:
        iss = self.iss
        opcode = iss.mem[iss.PC]
        if opcode == 0xC1:  # CALL a
            self.call_stack.append(
                {
                    "from": iss.PC,
                    "return": (iss.PC + 2) & 0xFF,
                    "target": iss.mem[(iss.PC + 1) & 0xFF],
                }
            )
        elif opcode == 0xF1 and self.call_stack:  # RET
            self.call_stack.pop()
        super()._step_one()
        if self.on_step is not None:
            self.on_step()


def _parse_address(text: str, labels: dict[str, int]) -> int:
    """Resolves a label, ``L_00xx``, ``$xx``, ``0xxx`` or a decimal address."""
    value = text.strip()
    if value in labels:
        return labels[value]
    if value.upper().startswith("L_"):
        value = "0x" + value[2:]
    elif value.startswith("$"):
        value = "0x" + value[1:]
    address = int(value, 0)
    if not 0 <= address <= 0xFF:
        raise ValueError("address must be in 0x00..0xFF")
    return address


class Session:
    """One assembled program plus its simulator state (guarded by a lock)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.source = DEFAULT_SOURCE
        self.data: list[int] = []
        self.labels: dict[str, int] = {}
        self.listing: list[tuple[int, list[int], str]] = []
        self.input_queue: bytearray = bytearray()
        self.history: list[dict] = []
        self.history_limit = 200
        self.dbg = TrackedDebugger([], out=lambda _message: None)
        self.load(DEFAULT_SOURCE)

    # ---- lifecycle -----------------------------------------------------
    def _install_input(self) -> None:
        """Simulated UART for the IDE: port 1 pops bytes, port 3 reports ready."""
        self.dbg.iss.in_fn = self._in_fn

    def _in_fn(self, port: int) -> int:
        if port == 1:
            return self.input_queue.pop(0) if self.input_queue else 0
        if port == 3:
            # bit0 rx_ready, bit1 tx_busy, bit2 overrun, bit3 rx_busy
            return (0x01 | 0x08) if self.input_queue else 0
        return (0x10 + port) & 0xFF

    def load(self, source: str) -> dict:
        data, labels, listing = ensamblar(source, base_dir=str(PROGRAMS))
        self.source = source
        self.data = list(data)
        self.labels = dict(labels)
        self.listing = listing
        self.input_queue.clear()
        self.history = []
        self.dbg = TrackedDebugger(
            self.data, self.labels, out=lambda _m: None, on_step=self._record
        )
        self._install_input()
        self._record()
        return self.state()

    def reset(self) -> dict:
        self.dbg.reset()
        self.input_queue.clear()
        self.history = []
        self._install_input()
        self._record()
        return self.state()

    def send_input(self, text: str) -> dict:
        self.input_queue.extend(text.encode("utf-8", "replace"))
        return self.state()

    def step(self, count: int, *, over: bool = False) -> dict:
        count = max(1, min(int(count), 100_000))
        if over:
            self.dbg.next(count)
        else:
            for _ in range(count):
                if self.dbg.iss.halted:
                    break
                self.dbg._step_one()
        return self.state()

    def run(self, limit: int) -> dict:
        limit = max(1, min(int(limit), 1_000_000))
        self.dbg.run(limit)
        return self.state()

    def set_breakpoint(self, target: str, enabled: bool = True, condition: str = "") -> dict:
        if not enabled:
            address = _parse_address(target, self.labels)
            self.dbg.breakpoints.discard(address)
            self.dbg.conditions.pop(address, None)
            self.dbg._condition_nodes.pop(address, None)
            return self.state()
        if condition.strip():
            self.dbg._add_breakpoint([target, "if", condition])
        else:
            self.dbg._add_breakpoint([target])
        return self.state()

    def set_watch(self, target: str, enabled: bool = True) -> dict:
        target = target.strip()
        if not target:
            raise ValueError("missing watch target")
        if not enabled:
            self.dbg.watches.pop(target, None)
            self.dbg.watches.pop(self.dbg._norm_watch(target), None)
            return self.state()
        if not self.dbg._valid_target(target):
            raise ValueError(f"unknown watch target '{target}'")
        self.dbg.watches[target] = self.dbg._read(target)
        return self.state()

    def write_memory(self, address: int, values: list[int]) -> dict:
        address = int(address)
        if not 0 <= address <= 0xFF:
            raise ValueError("address must be in 0x00..0xFF")
        for offset, value in enumerate(values):
            if address + offset > 0xFF:
                raise ValueError("write runs past the end of memory")
            self.dbg.iss.mem[address + offset] = int(value) & 0xFF
        self._record()
        return self.state()

    # ---- snapshots -----------------------------------------------------
    def _record(self) -> None:
        dbg = self.dbg
        iss = dbg.iss
        self.history.append(
            {
                "regs": list(iss.regs),
                "flags": [iss.fz, iss.fc, iss.fn, iss.fv, iss.fi],
                "SP": iss.SP,
                "PC": iss.PC,
                "IR": iss.IR,
                "halted": iss.halted,
                "mem": list(iss.mem),
                "outs": list(iss.outs),
                "cycles": dbg.cycles,
                "retired": dbg.retired,
                "call_stack": [dict(frame) for frame in dbg.call_stack],
                "watch_log": [dict(entry) for entry in dbg.watch_log],
            }
        )
        if len(self.history) > self.history_limit:
            del self.history[0]

    def rewind(self, index: int | None = None) -> dict:
        if not self.history:
            return self.state()
        if index is None:
            index = len(self.history) - 2
        if index < 0:
            index += len(self.history)
        index = max(0, min(index, len(self.history) - 1))
        snap = self.history[index]
        dbg = self.dbg
        iss = dbg.iss
        iss.regs[:] = snap["regs"]
        iss.fz, iss.fc, iss.fn, iss.fv, iss.fi = snap["flags"]
        iss.SP = snap["SP"]
        iss.PC = snap["PC"]
        iss.IR = snap["IR"]
        iss.halted = snap["halted"]
        iss.mem[:] = snap["mem"]
        iss.outs[:] = snap["outs"]
        dbg.cycles = snap["cycles"]
        dbg.retired = snap["retired"]
        dbg.call_stack = [dict(frame) for frame in snap["call_stack"]]
        dbg.watch_log = [dict(entry) for entry in snap["watch_log"]]
        self.history = self.history[: index + 1]
        return self.state()

    # ---- snapshot ------------------------------------------------------
    def state(self) -> dict:
        dbg = self.dbg
        iss = dbg.iss
        out = list(iss.outs)
        text = "".join(chr(b) if 32 <= b < 127 or b in (10, 13) else "." for b, _port in out)
        terminal = "".join(
            chr(b) if 32 <= b < 127 or b in (10, 13) else "." for b, port in out if port == 1
        )
        cpi = f"{dbg.cycles / dbg.retired:.2f}" if dbg.retired else None
        addresses_by_text: dict[str, list[int]] = {}
        for address, _data, line_text in self.listing:
            addresses_by_text.setdefault(line_text, []).append(address)
        source_lines = []
        for number, line in enumerate(self.source.splitlines(), start=1):
            key = line.rstrip()
            candidates = addresses_by_text.get(key)
            source_lines.append(
                {
                    "line": number,
                    "text": key,
                    "address": candidates.pop(0) if candidates else None,
                }
            )
        return {
            "ok": True,
            "bytes": len(self.data),
            "source": self.source,
            "examples": sorted(path.stem for path in PROGRAMS.glob("*.asm")),
            "labels": self.labels,
            "listing": [
                {"address": address, "bytes": data, "text": text}
                for address, data, text in self.listing
            ],
            "source_lines": source_lines,
            "disassembly": desensamblar(self.data) if self.data else [],
            "registers": {
                "A": iss.regs[0],
                "B": iss.regs[1],
                "C": iss.regs[2],
                "D": iss.regs[3],
                "PC": iss.PC,
                "SP": iss.SP,
                "IR": iss.IR,
            },
            "flags": {
                "Z": iss.fz,
                "C": iss.fc,
                "N": iss.fn,
                "V": iss.fv,
                "I": iss.fi,
            },
            "halted": iss.halted,
            "steps": dbg.retired,
            "cycles": dbg.cycles,
            "history_length": len(self.history),
            "can_rewind": len(self.history) > 1,
            "history": [
                {
                    "index": index,
                    "pc": snap["PC"],
                    "cycles": snap["cycles"],
                    "steps": snap["retired"],
                    "opcode": snap["mem"][snap["PC"]],
                }
                for index, snap in enumerate(
                    self.history[-40:], start=max(0, len(self.history) - 40)
                )
            ],
            "cpi": cpi,
            "breakpoints": sorted(dbg.breakpoints),
            "breakpoint_list": [
                {"address": address, "condition": dbg.conditions.get(address, "")}
                for address in sorted(dbg.breakpoints)
            ],
            "watches": [
                {"target": target, "value": value} for target, value in dbg.watches.items()
            ],
            "watch_log": list(dbg.watch_log),
            "call_stack": list(dbg.call_stack),
            "stack": [
                iss.mem[(iss.SP + 1 + i) & 0xFF] for i in range(0, min(16, max(0, 0xF0 - iss.SP)))
            ],
            "output": [{"byte": b, "port": port} for b, port in out],
            "output_text": text,
            "terminal_text": terminal,
            "pending_input": len(self.input_queue),
            "memory": list(iss.mem),
        }


SESSION = Session()


class Handler(BaseHTTPRequestHandler):
    server_version = "cpu8-ide/2.0"

    def log_message(self, fmt: str, *args) -> None:  # keep the console quiet
        sys.stderr.write("ide: " + (fmt % args) + "\n")

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload: dict) -> None:
        self._send(code, json.dumps(payload).encode(), "application/json")

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 1_000_000:
            raise ValueError("expected a small JSON body")
        return json.loads(self.rfile.read(length))

    def do_GET(self) -> None:  # noqa: N802
        if self.path in ("/", "/index.html"):
            self._send(200, INDEX_HTML.encode(), "text/html; charset=utf-8")
        elif self.path == "/api/state":
            with SESSION.lock:
                self._json(200, SESSION.state())
        elif self.path == "/api/tutorial":
            self._json(200, {"ok": True, "lessons": tutorial.LESSONS})
        else:
            self._json(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        try:
            body = self._read_json()
        except (ValueError, json.JSONDecodeError) as exc:
            self._json(400, {"ok": False, "error": str(exc)})
            return
        try:
            with SESSION.lock:
                if self.path == "/api/load":
                    self._json(200, SESSION.load(str(body.get("source", ""))))
                elif self.path == "/api/step":
                    over = bool(body.get("over", False))
                    self._json(200, SESSION.step(body.get("steps", 1), over=over))
                elif self.path == "/api/run":
                    self._json(200, SESSION.run(body.get("steps", 10_000)))
                elif self.path == "/api/reset":
                    self._json(200, SESSION.reset())
                elif self.path == "/api/rewind":
                    index = body.get("index")
                    self._json(
                        200,
                        SESSION.rewind(None if index is None else int(index)),
                    )
                elif self.path == "/api/breakpoint":
                    self._json(
                        200,
                        SESSION.set_breakpoint(
                            str(body.get("target", "")),
                            bool(body.get("enabled", True)),
                            str(body.get("condition", "")),
                        ),
                    )
                elif self.path == "/api/watch":
                    self._json(
                        200,
                        SESSION.set_watch(
                            str(body.get("target", "")), bool(body.get("enabled", True))
                        ),
                    )
                elif self.path == "/api/input":
                    self._json(200, SESSION.send_input(str(body.get("text", ""))))
                elif self.path == "/api/write":
                    raw = body.get("values", [body.get("value", 0)])
                    if not isinstance(raw, list):
                        raw = [raw]
                    values = [int(value) for value in raw]
                    self._json(200, SESSION.write_memory(int(body.get("address", 0)), values))
                elif self.path == "/api/tutorial/check":
                    self._json(
                        200,
                        tutorial.check(int(body.get("id", 0)), str(body.get("source", ""))),
                    )
                elif self.path == "/api/example":
                    name = str(body.get("name", ""))
                    examples = {path.stem for path in PROGRAMS.glob("*.asm")}
                    if name not in examples:
                        self._json(404, {"ok": False, "error": "unknown example"})
                    else:
                        text = (PROGRAMS / f"{name}.asm").read_text()
                        self._json(200, SESSION.load(text))
                else:
                    self._json(404, {"ok": False, "error": "not found"})
        except AssemblerError as exc:
            self._json(
                400,
                {"ok": False, "error": str(exc), "line": getattr(exc, "num_linea", None)},
            )
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc)})
        except Exception as exc:  # pragma: no cover - last-resort guard
            self._json(500, {"ok": False, "error": f"{type(exc).__name__}: {exc}"})


INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>cpu8 web IDE</title>
<style>
  :root { color-scheme: dark; --bg:#11151c; --panel:#1a2130; --ink:#d8e2f0;
          --dim:#7f8ea3; --accent:#5cc8ff; --ok:#7ee787; --bad:#ff7b72; }
  * { box-sizing: border-box; }
  body { margin:0; font:14px/1.45 ui-monospace, SFMono-Regular, Menlo, monospace;
         background:var(--bg); color:var(--ink); }
  header { padding:10px 16px; border-bottom:1px solid #2b3648; display:flex;
           gap:12px; align-items:baseline; }
  header h1 { font-size:16px; margin:0; color:var(--accent); }
  header span { color:var(--dim); font-size:12px; }
  main { display:grid; grid-template-columns: minmax(380px, 1fr) 420px;
         gap:12px; padding:12px; }
  @media (max-width: 1040px) { main { grid-template-columns: 1fr; } }
  section { background:var(--panel); border:1px solid #2b3648; border-radius:8px;
            padding:10px; min-width:0; }
  textarea { width:100%; height:320px; resize:vertical; background:#0d1117;
             color:var(--ink); border:1px solid #2b3648; border-radius:6px;
             padding:8px; font:inherit; tab-size:8; }
  input { background:#0d1117; color:var(--ink); border:1px solid #2b3648;
          border-radius:6px; padding:5px 7px; font:inherit; }
  input.small { width:72px; }
  button { background:#243247; color:var(--ink); border:1px solid #3b4d69;
           border-radius:6px; padding:6px 10px; font:inherit; cursor:pointer; }
  button:hover { border-color:var(--accent); color:var(--accent); }
  button.primary { background:#1f4a63; border-color:var(--accent); }
  .row { display:flex; gap:8px; flex-wrap:wrap; margin:8px 0; align-items:center; }
  pre { margin:6px 0; padding:8px; background:#0d1117; border-radius:6px;
        overflow:auto; max-height:260px; }
  .grid { display:grid; grid-template-columns: repeat(4, 1fr); gap:4px 12px; }
  .grid b { color:var(--dim); font-weight:normal; }
  .ok { color:var(--ok); } .bad { color:var(--bad); }
  .bp { color:var(--accent); cursor:pointer; }
  .listing { max-height:240px; overflow:auto; background:#0d1117; border-radius:6px;
             padding:6px; }
  .listing div { white-space:pre; cursor:pointer; padding:0 4px; border-radius:3px; }
  .listing div:hover { background:#243247; }
  .listing div.cur { background:#1f4a63; color:var(--accent); }
  #terminal { background:#0d1117; min-height:90px; max-height:220px; overflow:auto;
              white-space:pre-wrap; padding:8px; border-radius:6px; }
  h2 { font-size:13px; color:var(--accent); margin:6px 0; }
</style>
</head>
<body>
<header><h1>cpu8 web IDE</h1><span>assemble · breakpoints · watchpoints · cycles · UART terminal</span></header>
<main>
  <section>
    <h2>Guided lesson</h2>
    <div class="row">
      <select id="lesson" onchange="showLesson()"><option value="">choose a lesson…</option></select>
      <button onclick="loadLesson()">Load starter</button>
      <button onclick="checkLesson()">Check answer</button>
    </div>
    <div id="lessonText" class="listing" style="min-height:0"></div>
    <div id="lessonResult"></div>
    <h2>Assembly</h2>
    <textarea id="source" spellcheck="false"></textarea>
    <div class="row">
      <select id="examples" onchange="loadExample(this.value)">
        <option value="">load example…</option>
      </select>
      <button class="primary" onclick="load()">Assemble &amp; load</button>
      <button onclick="step(1)">Step</button>
      <button onclick="stepOver()">Step over</button>
      <button onclick="step(10)">Step ×10</button>
      <button onclick="run()">Run</button>
      <button onclick="reset()">Reset</button>
      <button onclick="rewind()">◀ Rewind</button>
    </div>
    <div class="row">
      <input id="timeline" type="range" min="0" max="0" value="0" style="flex:1"
             oninput="seek(this.value)">
      <span id="timelineLabel">timeline</span>
    </div>
    <div class="row">
      <button onclick="saveAsm()">Save .asm</button>
      <label><button onclick="document.getElementById('file').click()">Open .asm</button></label>
      <input id="file" type="file" accept=".asm,.s,.txt" style="display:none"
             onchange="openAsm(this)">
      <button onclick="saveSession()">Save session</button>
      <label><button onclick="document.getElementById('sessionFile').click()">Load session</button></label>
      <input id="sessionFile" type="file" accept=".json" style="display:none"
             onchange="openSession(this)">
    </div>
    <div id="status">ready</div>
    <div class="row">
      <input id="bp" class="small" placeholder="bp / label">
      <input id="bpCond" placeholder="if A == 5 (optional)">
      <button onclick="addBreakpoint()">Add breakpoint</button>
      <button onclick="clearBreakpoints()">Clear</button>
    </div>
    <h2>Breakpoints</h2>
    <pre id="breakpoints"></pre>
    <h2>Watches</h2>
    <div class="row">
      <input id="watch" class="small" placeholder="A / @0x80">
      <button onclick="addWatch()">Add watch</button>
    </div>
    <pre id="watches"></pre>
    <pre id="watchLog"></pre>
    <h2>Source / listing</h2>
    <div id="listing" class="listing"></div>
    <h2>Disassembly</h2>
    <pre id="disasm"></pre>
  </section>
  <section>
    <h2>State</h2>
    <pre id="state"></pre>
    <h2>Call stack</h2>
    <pre id="stack"></pre>
    <h2>UART terminal <span id="pending"></span></h2>
    <pre id="terminal"></pre>
    <div class="row">
      <input id="termInput" placeholder="type and press Enter" style="flex:1"
             onkeydown="if(event.key==='Enter') sendInput()">
      <button onclick="sendInput()">Send</button>
    </div>
    <h2>Output (raw)</h2>
    <pre id="output"></pre>
    <h2>Memory</h2>
    <pre id="memory"></pre>
    <div class="row">
      <input id="memAddr" class="small" placeholder="addr">
      <input id="memBytes" placeholder="bytes: 11 22 33">
      <button onclick="writeMemory()">Write</button>
    </div>
  </section>
</main>
<script>
const source = document.getElementById('source');
const statusEl = document.getElementById('status');
const stateEl = document.getElementById('state');
const outputEl = document.getElementById('output');
const memoryEl = document.getElementById('memory');
const stackEl = document.getElementById('stack');
const disasmEl = document.getElementById('disasm');
const bpEl = document.getElementById('breakpoints');
const watchEl = document.getElementById('watches');
const watchLogEl = document.getElementById('watchLog');
const listingEl = document.getElementById('listing');
const terminalEl = document.getElementById('terminal');
const pendingEl = document.getElementById('pending');
let breakpoints = [];
let watches = [];

async function api(path, body) {
  const r = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json'},
                               body: JSON.stringify(body || {})});
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || ('HTTP ' + r.status));
  return data;
}

function hex(n) { return n.toString(16).toUpperCase().padStart(2, '0'); }

function render(s) {
  const r = s.registers, f = s.flags;
  const timeline = document.getElementById('timeline');
  const history = s.history || [];
  if (history.length) {
    timeline.min = history[0].index;
    timeline.max = history[history.length - 1].index;
    timeline.value = timeline.max;
    document.getElementById('timelineLabel').textContent =
      'step ' + history[history.length - 1].steps + ' · ' +
      history[history.length - 1].cycles + ' cycles';
  }
  stateEl.innerHTML =
    '<div class="grid">' +
    '<b>A</b><span>' + hex(r.A) + '</span><b>B</b><span>' + hex(r.B) + '</span>' +
    '<b>C</b><span>' + hex(r.C) + '</span><b>D</b><span>' + hex(r.D) + '</span>' +
    '<b>PC</b><span>' + hex(r.PC) + '</span><b>SP</b><span>' + hex(r.SP) + '</span>' +
    '<b>IR</b><span>' + hex(r.IR) + '</span><b>steps</b><span>' + s.steps + '</span>' +
    '</div><div class="grid" style="margin-top:8px">' +
    '<b>Z</b><span>' + f.Z + '</span><b>C</b><span>' + f.C + '</span>' +
    '<b>N</b><span>' + f.N + '</span><b>V</b><span>' + f.V + '</span>' +
    '<b>I</b><span>' + f.I + '</span><b>cycles</b><span>' + s.cycles + '</span>' +
    '<b>CPI</b><span>' + (s.cpi || '-') + '</span><b>halted</b><span>' +
      (s.halted ? 'yes' : 'no') + '</span>' +
    '<b>history</b><span>' + s.history_length + '</span></div>';
  outputEl.textContent = s.output_text + '\\n\\n' +
    s.output.map(o => hex(o.byte) + '→' + o.port).join(' ');
  terminalEl.textContent = s.terminal_text || '';
  terminalEl.scrollTop = terminalEl.scrollHeight;
  pendingEl.textContent = s.pending_input ? '(' + s.pending_input + ' pending)' : '';
  let lines = [];
  for (let i = 0; i < 256; i += 16) {
    lines.push(hex(i) + ': ' + s.memory.slice(i, i + 16).map(hex).join(' '));
  }
  memoryEl.textContent = lines.join('\\n');
  stackEl.textContent = s.call_stack.length
    ? s.call_stack.map(f => 'from ' + hex(f.from) + ' -> ' + hex(f.target) +
                            ' (return ' + hex(f.return) + ')').join('\\n')
    : '(empty)';
  disasmEl.textContent = s.disassembly.join('\\n');

  breakpoints = s.breakpoint_list || [];
  bpEl.innerHTML = breakpoints.length
    ? breakpoints.map(b => '<span class="bp" onclick="removeBreakpoint(' + b.address +
        ')">' + hex(b.address) + (b.condition ? ' if ' + b.condition : '') +
        ' ×</span>').join('  ')
    : '(none)';

  watches = s.watches || [];
  watchEl.innerHTML = watches.length
    ? watches.map(w => '<span class="bp" onclick="removeWatch(\\'' + w.target +
        '\\')">' + w.target + ' = ' + hex(w.value) + ' ×</span>').join('  ')
    : '(none)';
  watchLogEl.textContent = (s.watch_log || []).slice(-8).map(w =>
    'step ' + w.step + ' PC=' + hex(w.pc) + ' ' + w.target + ': ' +
    (w.old === null ? '?' : hex(w.old)) + ' -> ' + hex(w.new)).join('\\n');

  listingEl.innerHTML = '';
  for (const line of s.source_lines || []) {
    const div = document.createElement('div');
    const mark = line.address === null ? '    ' : hex(line.address);
    div.textContent = String(line.line).padStart(3, ' ') + '  ' + mark + '  ' + line.text;
    if (line.address !== null) {
      if (line.address === s.registers.PC) div.className = 'cur';
      div.onclick = () => setBreakpointAt(line.address);
    }
    listingEl.appendChild(div);
  }

  statusEl.innerHTML = '<span class="ok">' + s.bytes + ' bytes</span>' +
      (Object.keys(s.labels).length ? ' · ' +
        Object.entries(s.labels).map(([k, v]) => k + '=' + hex(v)).join(', ') : '');
}

async function restore(s) {
  for (const b of breakpoints) {
    try {
      s = await api('/api/breakpoint',
                    {target: '0x' + hex(b.address), enabled: true,
                     condition: b.condition || ''});
    } catch (e) { /* the label may no longer exist */ }
  }
  for (const w of watches) {
    try { s = await api('/api/watch', {target: w.target, enabled: true}); }
    catch (e) { /* ignore stale watches */ }
  }
  return s;
}

async function load() {
  try {
    const s = await restore(await api('/api/load', {source: source.value}));
    render(s);
  } catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
}
async function step(n) {
  try { render(await api('/api/step', {steps: n, over: false})); }
  catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
}
async function stepOver() {
  try { render(await api('/api/step', {steps: 1, over: true})); }
  catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
}
async function run() {
  try { render(await api('/api/run', {steps: 100000})); }
  catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
}
async function reset() {
  try { render(await api('/api/reset', {})); }
  catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
}
async function seek(index) {
  try { render(await api('/api/rewind', {index: parseInt(index)})); }
  catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
}
async function showLesson() {
  const id = document.getElementById('lesson').value;
  if (!id) return;
  const lesson = lessons.find(l => String(l.id) === id);
  document.getElementById('lessonText').textContent =
    lesson ? lesson.title + '\n\n' + lesson.prompt : '';
}
async function loadLesson() {
  const id = document.getElementById('lesson').value;
  if (!id) return;
  const lesson = lessons.find(l => String(l.id) === id);
  if (!lesson) return;
  source.value = lesson.starter;
  showLesson();
  statusEl.textContent = 'lesson ' + id + ': starter loaded';
}
async function checkLesson() {
  const id = document.getElementById('lesson').value;
  if (!id) return;
  try {
    const r = await api('/api/tutorial/check', {id: parseInt(id), source: source.value});
    document.getElementById('lessonResult').innerHTML = r.ok
      ? '<span class="ok">Correct — output ' + JSON.stringify(r.output) + '</span>'
      : '<span class="bad">' + (r.error || 'not yet') +
        (r.output !== undefined ? ' (got ' + JSON.stringify(r.output) +
          ', expected ' + JSON.stringify(r.expected) + ')' : '') + '</span>';
  } catch (e) {
    document.getElementById('lessonResult').innerHTML = '<span class="bad">' + e.message + '</span>';
  }
}
async function rewind() {
  try { render(await api('/api/rewind', {})); }
  catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
}
async function addBreakpoint(condition) {
  const target = document.getElementById('bp').value.trim();
  if (!target) return;
  const cond = condition === undefined ? document.getElementById('bpCond').value.trim() : condition;
  try {
    render(await api('/api/breakpoint', {target: target, enabled: true, condition: cond}));
  } catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
}
async function setBreakpointAt(address) {
  try {
    render(await api('/api/breakpoint',
                     {target: '0x' + hex(address), enabled: true, condition: ''}));
  } catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
}
async function removeBreakpoint(address) {
  try { render(await api('/api/breakpoint', {target: '0x' + hex(address), enabled: false})); }
  catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
}
async function clearBreakpoints() {
  for (const b of breakpoints.slice()) await removeBreakpoint(b.address);
}
async function addWatch() {
  const target = document.getElementById('watch').value.trim();
  if (!target) return;
  try { render(await api('/api/watch', {target: target, enabled: true})); }
  catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
}
async function removeWatch(target) {
  try { render(await api('/api/watch', {target: target, enabled: false})); }
  catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
}
async function sendInput() {
  const input = document.getElementById('termInput');
  const text = input.value;
  if (!text) return;
  input.value = '';
  try { render(await api('/api/input', {text: text + '\\n'})); }
  catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
}
async function writeMemory() {
  const address = document.getElementById('memAddr').value.trim();
  const raw = document.getElementById('memBytes').value.trim();
  if (!address || !raw) return;
  const values = raw.split(/[\\s,]+/).filter(Boolean).map(x => parseInt(x, 16));
  try { render(await api('/api/write', {address: parseInt(address, 16), values: values})); }
  catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
}
async function loadExample(name) {
  if (!name) return;
  try {
    const s = await restore(await api('/api/example', {name: name}));
    source.value = s.source;
    render(s);
  } catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
}
function saveAsm() {
  const blob = new Blob([source.value], {type: 'text/plain'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'program.asm';
  a.click();
  URL.revokeObjectURL(a.href);
}
async function openAsm(input) {
  const file = input.files && input.files[0];
  if (!file) return;
  source.value = await file.text();
  input.value = '';
}
function saveSession() {
  const blob = new Blob([JSON.stringify(
    {source: source.value, breakpoints: breakpoints, watches: watches}, null, 2)],
    {type: 'application/json'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'cpu8-session.json';
  a.click();
  URL.revokeObjectURL(a.href);
}
async function openSession(input) {
  const file = input.files && input.files[0];
  if (!file) return;
  const session = JSON.parse(await file.text());
  source.value = session.source || '';
  breakpoints = session.breakpoints || [];
  watches = session.watches || [];
  input.value = '';
  await load();
}

let lessons = [];
fetch('/api/tutorial').then(r => r.json()).then(t => {
  lessons = t.lessons || [];
  const select = document.getElementById('lesson');
  for (const lesson of lessons) {
    const option = document.createElement('option');
    option.value = String(lesson.id);
    option.textContent = lesson.id + '. ' + lesson.title;
    select.appendChild(option);
  }
});
fetch('/api/state').then(r => r.json()).then(s => {
  source.value = s.source;
  const select = document.getElementById('examples');
  for (const name of s.examples) {
    const option = document.createElement('option');
    option.value = name; option.textContent = name; select.appendChild(option);
  }
  render(s);
});
</script>
</body>
</html>
"""


def make_server(host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), Handler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="cpu8 local web IDE")
    parser.add_argument("--host", default="127.0.0.1", help="bind address")
    parser.add_argument("--port", type=int, default=8000, help="TCP port")
    args = parser.parse_args(argv)
    server = make_server(args.host, args.port)
    host, port = server.server_address[:2]
    print(f"cpu8 web IDE: http://{host}:{port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
