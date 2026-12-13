#!/usr/bin/env python3
"""Tests for the host console protocol (no hardware required)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "tools"))

import console  # noqa: E402


def test_parse_hex_file(tmp_path: Path) -> None:
    image = tmp_path / "prog.hex"
    image.write_text("10\n09 ; comment\n\nE0\n")
    assert console.parse_hex_file(image) == bytes([0x10, 0x09, 0xE0])


def test_parse_hex_file_rejects_bad_byte(tmp_path: Path) -> None:
    image = tmp_path / "prog.hex"
    image.write_text("100\n")
    with pytest.raises(ValueError, match="out of range"):
        console.parse_hex_file(image)


def test_parse_hex_file_rejects_empty(tmp_path: Path) -> None:
    image = tmp_path / "prog.hex"
    image.write_text("; nothing\n")
    with pytest.raises(ValueError, match="empty"):
        console.parse_hex_file(image)


def test_monitor_image_fits_below_load_window() -> None:
    data = console.parse_hex_file(RAIZ / "programs" / "monitor.hex")
    assert len(data) <= console.LOAD_MIN


def test_check_image_accepts_monitor_window() -> None:
    console.check_image(0x90, bytes(0xE0 - 0x90))
    console.check_image(0xDF, b"\x00")


@pytest.mark.parametrize(
    ("origin", "size", "match"),
    [
        (0x8F, 1, "overlaps the monitor"),
        (0x90, 0, "empty"),
        (0xE0, 0x11, "past the stack"),
        (0x90, 0x100, "too large"),
    ],
)
def test_check_image_rejects_invalid(origin: int, size: int, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        console.check_image(origin, bytes(size))


def test_normalize_image_strips_org_padding() -> None:
    image = bytes(0x90) + b"\x10\x5a\xf0"
    assert console.normalize_image(0x90, image) == b"\x10\x5a\xf0"


def test_normalize_image_keeps_unpadded_code() -> None:
    assert console.normalize_image(0x90, b"\x10\x5a\xf0") == b"\x10\x5a\xf0"


def test_load_frame_layout() -> None:
    frame = console.load_frame(0x90, b"\x01\x02\x03")
    assert frame == b"L\x90\x03\x01\x02\x03"


def test_run_frame() -> None:
    assert console.run_frame(0x90) == b"G\x90"
    with pytest.raises(ValueError, match="origin"):
        console.run_frame(0x8F)
