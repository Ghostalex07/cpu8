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
    console.check_image(0xB0, bytes(0xE0 - 0xB0))
    console.check_image(0xDF, b"\x00")


@pytest.mark.parametrize(
    ("origin", "size", "match"),
    [
        (0xAF, 1, "overlaps the monitor"),
        (0xB0, 0, "empty"),
        (0xE0, 0x11, "past the stack"),
        (0xB0, 0x100, "too large"),
    ],
)
def test_check_image_rejects_invalid(origin: int, size: int, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        console.check_image(origin, bytes(size))


def test_normalize_image_strips_org_padding() -> None:
    image = bytes(0xB0) + b"\x10\x5a\xf0"
    assert console.normalize_image(0xB0, image) == b"\x10\x5a\xf0"


def test_normalize_image_keeps_unpadded_code() -> None:
    assert console.normalize_image(0xB0, b"\x10\x5a\xf0") == b"\x10\x5a\xf0"


def test_load_frame_layout() -> None:
    frame = console.load_frame(0xB0, b"\x01\x02\x03")
    assert frame == b"L\xb0\x03\x01\x02\x03"


def test_run_frame() -> None:
    assert console.run_frame(0xB0) == b"G\xb0"
    with pytest.raises(ValueError, match="origin"):
        console.run_frame(0xAF)


def test_read_frame() -> None:
    assert console.read_frame(0xB0, 3) == b"R\xb0\x03"
    with pytest.raises(ValueError, match="length"):
        console.read_frame(0xB0, 0)
    with pytest.raises(ValueError, match="past the 256-byte memory"):
        console.read_frame(0xF0, 0x11)


def test_verify_image_accepts_equal_data() -> None:
    console.verify_image(0xB0, b"\x11\x22", b"\x11\x22")


def test_verify_image_reports_the_first_difference() -> None:
    with pytest.raises(console.ProtocolError, match="0xb2: expected 33, got 44"):
        console.verify_image(0xB0, b"\x11\x22\x33", b"\x11\x22\x44")


def test_verify_image_rejects_length_mismatch() -> None:
    with pytest.raises(console.ProtocolError, match="length mismatch"):
        console.verify_image(0xB0, b"\x11\x22", b"\x11")


def test_parser_exposes_verify_and_peek() -> None:
    parser = console.build_parser()
    assert parser.parse_args(["verify", "x.hex"]).func is console.cmd_verify
    assert parser.parse_args(["peek", "0xB0"]).address == 0xB0
    assert parser.parse_args(["load", "x.hex", "--verify"]).verify is True
