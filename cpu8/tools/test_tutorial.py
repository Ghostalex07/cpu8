"""Tests for the guided lessons (tools/tutorial.py)."""

from __future__ import annotations

import pytest

import tutorial


def test_every_reference_solution_passes():
    for lesson in tutorial.LESSONS:
        result = tutorial.check(lesson["id"], lesson["solution"])
        assert result["ok"] is True, (lesson["id"], result)
        assert result["output"] == lesson["expected"]


def test_wrong_answer_reports_output_and_expected():
    result = tutorial.check(1, "        HLT\n")
    assert result["ok"] is False
    assert result["output"] == []
    assert result["expected"] == [0x2A]


def test_unknown_lesson_is_rejected():
    with pytest.raises(ValueError):
        tutorial.get(99)
