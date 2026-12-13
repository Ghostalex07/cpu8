#!/usr/bin/env python3
"""Instruction-level profile of the halt-based demo programs.

Runs the debugger's control-FSM cycle model headlessly and reports where the
executed instructions and cycles go (per program counter).  Useful to find the
hot loops before optimising an algorithm or the ISA.

Run ``make profile`` or ``python3 tools/profile.py [program ...]``.  Programs
that never halt are skipped, as in ``tools/bench.py``.
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
for _sub in ("tools", "asm"):
    if str(_ROOT / _sub) not in sys.path:
        sys.path.insert(0, str(_ROOT / _sub))

import bench  # noqa: E402
import debugger  # noqa: E402

PROG_DIR = _ROOT / "programs"
SKIP = bench.SKIP
DEFAULT_PROGRAMS = bench.DEFAULT_PROGRAMS


def profile(name: str, max_steps: int = 200000) -> dict[int, tuple[int, int]]:
    """Return ``{pc: (instructions, cycles)}`` for one program."""
    mem = bench.read_hex(PROG_DIR / f"{name}.hex")
    irq_at = 16 if name == "irq" else None
    dbg = debugger.Debugger(
        mem,
        irq_vector=0x10 if irq_at is not None else 0x08,
        irq_at=irq_at,
        max_steps=max_steps,
        out=lambda *_args, **_kwargs: None,
    )
    hist: dict[int, tuple[int, int]] = defaultdict(lambda: (0, 0))
    while not dbg.iss.halted and dbg.retired < max_steps:
        pc = dbg.iss.PC
        before = dbg.cycles
        dbg._step_one()  # noqa: SLF001 - the debugger is the cycle model
        insn, cycles = hist[pc]
        hist[pc] = (insn + 1, cycles + (dbg.cycles - before))
    return dict(hist)


def print_profile(name: str, hist: dict[int, tuple[int, int]], top: int) -> None:
    total_i = sum(i for i, _c in hist.values())
    total_c = sum(c for _i, c in hist.values())
    print(f"\n{name}: {total_i} instructions, {total_c} cycles")
    print(f"  {'addr':>4}  {'insn':>7}  {'cycles':>7}  {'%cycles':>7}")
    for pc, (insn, cycles) in sorted(hist.items(), key=lambda kv: -kv[1][1])[:top]:
        share = 100.0 * cycles / total_c if total_c else 0.0
        print(f"  {pc:04x}  {insn:7d}  {cycles:7d}  {share:6.1f}%")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("programs", nargs="*", help="program names (default: all halt-based demos)")
    parser.add_argument("--top", type=int, default=8, help="rows per program (default 8)")
    args = parser.parse_args(argv)
    names = args.programs or DEFAULT_PROGRAMS
    for name in names:
        if name in SKIP:
            continue
        print_profile(name, profile(name), args.top)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
