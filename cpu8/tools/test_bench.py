#!/usr/bin/env python3
"""Smoke test for the headless cycle benchmark."""

from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "tools"))

import bench  # noqa: E402


def test_anditest_halts_with_cycles() -> None:
    insn, cycles = bench.benchmark("anditest")
    assert insn > 0
    assert cycles >= 2 * insn
