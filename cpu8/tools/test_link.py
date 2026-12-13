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


def test_link_checks_exported_interfaces(tmp_path):
    main = _write(
        tmp_path / "main.asm",
        ".extern add\n        LDI A, 2\n        CALL add\n        OUT A\n        HLT\n",
    )
    helper = _write(
        tmp_path / "helper.asm",
        ".global add\nadd:    LDI A, 8\n        RET\n",
    )
    data, labels, _listing = link.link([main, helper], base_dir=tmp_path)
    assert labels["add"] == 6
    cpu = ISS(data)
    cpu.run(max_steps=100)
    assert cpu.outs == [(8, 0)]


def test_link_rejects_missing_export(tmp_path):
    main = _write(
        tmp_path / "main.asm",
        ".extern missing\n        CALL missing\n        HLT\n",
    )
    helper = _write(tmp_path / "helper.asm", ".global add\nadd: RET\n")
    try:
        link.link([main, helper], base_dir=tmp_path)
    except link.LinkError as exc:
        assert "missing" in str(exc)
        assert "not exported" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("missing export was accepted")


def test_link_rejects_duplicate_exports(tmp_path):
    first = _write(tmp_path / "a.asm", ".global start\nstart: RET\n")
    second = _write(tmp_path / "b.asm", ".global start\nstart: RET\n")
    try:
        link.link([first, second], base_dir=tmp_path)
    except link.LinkError as exc:
        assert "exported by both" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("duplicate export was accepted")
