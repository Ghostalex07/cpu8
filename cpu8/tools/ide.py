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

    def __init__(self, *args, **kwargs) -> None:
        self.call_stack: list[dict] = []
        super().__init__(*args, **kwargs)

    def reset(self) -> None:
        super().reset()
        self.call_stack = []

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
        self.dbg = TrackedDebugger([], out=lambda _message: None)
        self.load(DEFAULT_SOURCE)

    # ---- lifecycle -----------------------------------------------------
    def load(self, source: str) -> dict:
        data, labels, listing = ensamblar(source, base_dir=str(PROGRAMS))
        self.source = source
        self.data = list(data)
        self.labels = dict(labels)
        self.listing = listing
        self.dbg = TrackedDebugger(self.data, self.labels, out=lambda _m: None)
        return self.state()

    def reset(self) -> dict:
        self.dbg.reset()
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

    def set_breakpoint(self, target: str, enabled: bool = True) -> dict:
        address = _parse_address(target, self.labels)
        if enabled:
            self.dbg.breakpoints.add(address)
        else:
            self.dbg.breakpoints.discard(address)
            self.dbg.conditions.pop(address, None)
            self.dbg._condition_nodes.pop(address, None)
        return self.state()

    def write_memory(self, address: int, values: list[int]) -> dict:
        address = int(address)
        if not 0 <= address <= 0xFF:
            raise ValueError("address must be in 0x00..0xFF")
        for offset, value in enumerate(values):
            if address + offset > 0xFF:
                raise ValueError("write runs past the end of memory")
            self.dbg.iss.mem[address + offset] = int(value) & 0xFF
        return self.state()

    # ---- snapshot ------------------------------------------------------
    def state(self) -> dict:
        dbg = self.dbg
        iss = dbg.iss
        out = list(iss.outs)
        text = "".join(chr(b) if 32 <= b < 127 else "." for b, _port in out)
        cpi = f"{dbg.cycles / dbg.retired:.2f}" if dbg.retired else None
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
            "cpi": cpi,
            "breakpoints": sorted(dbg.breakpoints),
            "call_stack": list(dbg.call_stack),
            "stack": [
                iss.mem[(iss.SP + 1 + i) & 0xFF] for i in range(0, min(16, max(0, 0xF0 - iss.SP)))
            ],
            "output": [{"byte": b, "port": port} for b, port in out],
            "output_text": text,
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
                elif self.path == "/api/breakpoint":
                    self._json(
                        200,
                        SESSION.set_breakpoint(
                            str(body.get("target", "")), bool(body.get("enabled", True))
                        ),
                    )
                elif self.path == "/api/write":
                    raw = body.get("values", [body.get("value", 0)])
                    if not isinstance(raw, list):
                        raw = [raw]
                    values = [int(value) for value in raw]
                    self._json(200, SESSION.write_memory(int(body.get("address", 0)), values))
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
        except (ValueError, AssemblerError) as exc:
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
  h2 { font-size:13px; color:var(--accent); margin:6px 0; }
</style>
</head>
<body>
<header><h1>cpu8 web IDE</h1><span>assemble · breakpoints · step · cycles · inspect</span></header>
<main>
  <section>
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
      <button onclick="saveAsm()">Save .asm</button>
      <label><button onclick="document.getElementById('file').click()">Open .asm</button></label>
      <input id="file" type="file" accept=".asm,.s,.txt" style="display:none"
             onchange="openAsm(this)">
    </div>
    <div id="status">ready</div>
    <div class="row">
      <input id="bp" class="small" placeholder="bp / label">
      <button onclick="addBreakpoint()">Add breakpoint</button>
      <button onclick="clearBreakpoints()">Clear</button>
    </div>
    <h2>Breakpoints</h2>
    <pre id="breakpoints"></pre>
    <h2>Disassembly</h2>
    <pre id="disasm"></pre>
  </section>
  <section>
    <h2>State</h2>
    <pre id="state"></pre>
    <h2>Call stack</h2>
    <pre id="stack"></pre>
    <h2>Output</h2>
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
let breakpoints = [];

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
      (s.halted ? 'yes' : 'no') + '</span></div>';
  outputEl.textContent = s.output_text + '\\n\\n' +
    s.output.map(o => hex(o.byte) + '→' + o.port).join(' ');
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
  breakpoints = s.breakpoints || [];
  bpEl.innerHTML = breakpoints.length
    ? breakpoints.map(a => '<span class="bp" onclick="removeBreakpoint(' + a + ')">' +
                           hex(a) + ' ×</span>').join('  ')
    : '(none)';
  statusEl.innerHTML = '<span class="ok">' + s.bytes + ' bytes</span>' +
      (Object.keys(s.labels).length ? ' · ' +
        Object.entries(s.labels).map(([k, v]) => k + '=' + hex(v)).join(', ') : '');
}

async function load() {
  try { render(await api('/api/load', {source: source.value})); }
  catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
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
async function addBreakpoint() {
  const target = document.getElementById('bp').value.trim();
  if (!target) return;
  try { render(await api('/api/breakpoint', {target: target, enabled: true})); }
  catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
}
async function removeBreakpoint(address) {
  try { render(await api('/api/breakpoint', {target: '0x' + hex(address), enabled: false})); }
  catch (e) { statusEl.innerHTML = '<span class="bad">' + e.message + '</span>'; }
}
async function clearBreakpoints() {
  for (const address of breakpoints.slice()) await removeBreakpoint(address);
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
    const s = await api('/api/example', {name: name});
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
