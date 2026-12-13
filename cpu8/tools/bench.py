#!/usr/bin/env python3
"""Cycle-cost benchmark for the halt-based demo programs.

The reference model is functional, but ``tools/debugger.py`` models the control
FSM cycle cost (2 cycles per byte, +1 for ``S_IN``, +1 for the second
``ADCW``/``SUBW`` exec cycle).  This tool runs that model headlessly and prints
instructions, cycles and CPI per program, which is handy when comparing an ISA
or FSM change against the baseline.

Run with ``make bench`` or ``python3 tools/bench.py [program ...]``.
Programs that never halt (``monitor``, ``pmod``, ``timer``, ``uart_echo``) are
skipped: a benchmark needs a fixed instruction count.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
for _sub in ("tools", "asm"):
    if str(_ROOT / _sub) not in sys.path:
        sys.path.insert(0, str(_ROOT / _sub))

import debugger  # noqa: E402

PROG_DIR = _ROOT / "programs"
SKIP = {"monitor", "pmod", "timer", "uart_echo", "hello"}
DEFAULT_PROGRAMS = sorted(p.stem for p in PROG_DIR.glob("*.hex") if p.stem not in SKIP)


def read_hex(path: Path) -> list[int]:
    return [int(line, 16) for line in path.read_text().splitlines() if line.strip()]


def benchmark(name: str, max_steps: int = 200000) -> tuple[int, int]:
    mem = read_hex(PROG_DIR / f"{name}.hex")
    irq_at = 16 if name == "irq" else None
    dbg = debugger.Debugger(
        mem,
        irq_vector=0x10 if irq_at is not None else 0x08,
        irq_at=irq_at,
        max_steps=max_steps,
        out=lambda *_args, **_kwargs: None,
    )
    while not dbg.iss.halted and dbg.retired < max_steps:
        dbg._step_one()  # noqa: SLF001 - the debugger is the cycle model
    return dbg.retired, dbg.cycles


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("programs", nargs="*", help="program names (default: all halt-based demos)")
    args = parser.parse_args(argv)
    names = args.programs or DEFAULT_PROGRAMS
    print(f"{'program':<14} {'insn':>7} {'cycles':>8} {'CPI':>6}")
    total_i = total_c = 0
    for name in names:
        if name in SKIP:
            print(f"{name:<14} {'skipped':>7}")
            continue
        insn, cycles = benchmark(name)
        cpi = f"{cycles / insn:.2f}" if insn else "-"
        total_i += insn
        total_c += cycles
        print(f"{name:<14} {insn:>7} {cycles:>8} {cpi:>6}")
    if total_i:
        print(f"{'TOTAL':<14} {total_i:>7} {total_c:>8} {total_c / total_i:>6.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
