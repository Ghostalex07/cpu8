"""Smoke tests for the invariant fuzzer."""

from __future__ import annotations

import random

import fuzziss


def test_fuzz_smoke():
    rng = random.Random(11)
    for case in range(10):
        fuzziss.check_case(fuzziss._program(rng), 1000 + case)
