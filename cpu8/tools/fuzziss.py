#!/usr/bin/env python3
"""Invariant fuzzer for the reference simulator (tools/iss.py).

Random byte streams are executed twice with the same deterministic input
model.  The fuzzer checks that:

* neither run crashes or leaves the machine in an impossible state;
* both runs produce exactly the same trace and output (determinism);
* every register, flag, PC, SP and memory byte stays in range;

It is a fast, dependency-free complement to the RTL/ISS differential test: it
finds state-corruption bugs in the model without needing iverilog or Verilator.

Usage::

    make fuzz
    python3 tools/fuzziss.py --cases 500 --seed 7
"""

from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.iss import ISS  # noqa: E402

MASK = 0xFF
MAX_STEPS = 2000


def _program(rng: random.Random) -> list[int]:
    """A random program that always ends in HLT."""
    length = rng.randint(8, 48)
    program = [rng.randrange(256) for _ in range(length)]
    program[-1] = 0xF0  # HLT, so most programs terminate on their own
    return program


def _run(program: list[int], seed: int) -> ISS:
    """Runs a program with a deterministic pseudo-random input model."""
    counter = {"n": 0}

    def in_fn(port: int) -> int:
        counter["n"] += 1
        return (seed * 131 + counter["n"] * 17 + port * 29) & MASK

    cpu = ISS(program, in_fn=in_fn)
    cpu.run(max_steps=MAX_STEPS)
    return cpu


def check_case(program: list[int], seed: int) -> None:
    first = _run(program, seed)
    second = _run(program, seed)
    assert first.rows == second.rows, "trace is not deterministic"
    assert first.outs == second.outs, "output is not deterministic"

    for cpu in (first, second):
        assert 0 <= cpu.PC <= MASK, f"PC out of range: {cpu.PC}"
        assert 0 <= cpu.SP <= MASK, f"SP out of range: {cpu.SP}"
        assert all(0 <= value <= MASK for value in cpu.regs), "register out of range"
        assert all(0 <= value <= MASK for value in cpu.mem), "memory out of range"
        assert all(flag in (0, 1) for flag in (cpu.fz, cpu.fc, cpu.fn, cpu.fv, cpu.fi)), (
            "flag is not a bit"
        )
        assert all(0 <= byte <= MASK and 0 <= port <= 3 for byte, port in cpu.outs), (
            "output byte/port out of range"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="fuzz the cpu8 reference simulator")
    parser.add_argument("--cases", type=int, default=200)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args(argv)
    rng = random.Random(args.seed)
    for case in range(args.cases):
        check_case(_program(rng), args.seed * 1000 + case)
    print(f"FUZZ: {args.cases} cases OK (seed {args.seed})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
