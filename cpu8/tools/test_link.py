"""Tests for the source-level linker (tools/link.py)."""

from __future__ import annotations

import link
from iss import ISS


def _write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


def test_link_resolves_cross_module_calls(tmp_path):
    main = _write(
        tmp_path / "main.asm",
        """\
        LDI A, 3
        CALL helper
        OUT A
        HLT
""",
    )
    helper = _write(
        tmp_path / "helper.asm",
        """\
helper: LDI A, 7
        RET
""",
    )
    data, labels, _listing = link.link([main, helper], base_dir=tmp_path)
    assert labels["helper"] == 6
    cpu = ISS(data)
    cpu.run(max_steps=100)
    assert cpu.halted
    assert cpu.outs == [(7, 0)]


def test_link_keeps_each_module_org(tmp_path):
    first = _write(tmp_path / "first.asm", "        LDI A, 1\n        HLT\n")
    second = _write(
        tmp_path / "second.asm",
        """\
        .org 0x0010
entry:  LDI B, 2
        HLT
""",
    )
    data, labels, _listing = link.link([first, second], base_dir=tmp_path)
    assert labels["entry"] == 0x10
    assert len(data) >= 0x13
    assert data[0x10] == 0x14  # LDI B, imm


def test_link_rejects_duplicate_labels(tmp_path):
    first = _write(tmp_path / "a.asm", "start: LDI A, 1\n")
    second = _write(tmp_path / "b.asm", "start: LDI A, 2\n")
    try:
        link.link([first, second], base_dir=tmp_path)
    except Exception as exc:  # AssemblerError carries the line
        assert "start" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("duplicate label was accepted")


def test_link_resolves_includes_from_each_module(tmp_path):
    lib = tmp_path / "lib"
    lib.mkdir()
    _write(lib / "helper.inc", "helper: LDI A, 9\n        RET\n")
    main = _write(
        tmp_path / "main.asm",
        """\
        CALL helper
        OUT A
        HLT
        .include "lib/helper.inc"
""",
    )
    data, labels, _listing = link.link([main], base_dir=tmp_path)
    assert labels["helper"] == 4
    cpu = ISS(data)
    cpu.run(max_steps=100)
    assert cpu.outs == [(9, 0)]
