#!/usr/bin/env python3
"""Smoke tests for the instruction profiler."""

from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "tools"))

import profile  # noqa: E402


def test_profile_accounts_for_every_instruction() -> None:
    hist = profile.profile("anditest")
    assert sum(insn for insn, _cycles in hist.values()) > 0
    assert all(cycles >= insn for insn, cycles in hist.values())


def test_profile_reports_the_hot_loop() -> None:
    hist = profile.profile("countdown")
    _top_pc, (top_insn, _cycles) = max(hist.items(), key=lambda kv: kv[1][0])
    assert top_insn >= 2
