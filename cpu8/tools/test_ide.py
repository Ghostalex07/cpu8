"""Tests for the local web IDE (tools/ide.py)."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

import ide


def _server():
    server = ide.make_server(port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    return server, f"http://{host}:{port}"


def _post(base: str, path: str, payload: dict) -> tuple[int, dict]:
    data = json.dumps(payload).encode()
    request = urllib.request.Request(
        base + path, data=data, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, json.load(exc)


def test_ide_serves_page_and_runs_a_program():
    server, base = _server()
    try:
        with urllib.request.urlopen(base + "/", timeout=5) as response:
            page = response.read().decode()
        assert "cpu8 web IDE" in page
        assert "Assemble &amp; load" in page

        with urllib.request.urlopen(base + "/api/state", timeout=5) as response:
            initial = json.load(response)
        assert initial["source"] == ide.DEFAULT_SOURCE
        assert "countdown" in initial["examples"]

        status, assembled = _post(base, "/api/load", {"source": ide.DEFAULT_SOURCE})
        assert status == 200
        assert assembled["ok"] is True
        assert assembled["bytes"] == 9
        assert assembled["labels"] == {"loop": 2}

        status, stepped = _post(base, "/api/step", {"steps": 1})
        assert status == 200
        assert stepped["registers"]["PC"] == 2
        assert stepped["registers"]["A"] == 0

        status, final = _post(base, "/api/run", {"steps": 1000})
        assert status == 200
        assert final["halted"] is True
        assert [item["byte"] for item in final["output"]] == [5, 4, 3, 2, 1, 0x41]
        assert len(final["memory"]) == 256
        assert final["memory"][0] == 0x14

        status, reset = _post(base, "/api/reset", {})
        assert status == 200
        assert reset["registers"]["PC"] == 0
        assert reset["halted"] is False

        status, example = _post(base, "/api/example", {"name": "countdown"})
        assert status == 200
        assert example["source"] == (ide.PROGRAMS / "countdown.asm").read_text()
        status, missing = _post(base, "/api/example", {"name": "../README"})
        assert status == 404
        assert missing["ok"] is False
    finally:
        server.shutdown()
        server.server_close()


def test_ide_reports_assembler_errors():
    server, base = _server()
    try:
        status, result = _post(base, "/api/load", {"source": "NOPE A, 1\n"})
        assert status == 400
        assert result["ok"] is False
        assert "NOPE" in result["error"]
    finally:
        server.shutdown()
        server.server_close()


def test_ide_breakpoints_cycles_memory_and_step_over():
    server, base = _server()
    try:
        status, loaded = _post(base, "/api/load", {"source": ide.DEFAULT_SOURCE})
        assert status == 200
        assert "LDI" in loaded["disassembly"][0]

        status, state = _post(base, "/api/breakpoint", {"target": "loop", "enabled": True})
        assert status == 200
        assert state["breakpoints"] == [2]

        status, state = _post(base, "/api/step", {"steps": 1})
        assert status == 200
        assert state["cycles"] == 3
        assert state["cpi"] == "3.00"

        # Running stops before executing the instruction at the breakpoint.
        status, state = _post(base, "/api/run", {"steps": 1000})
        assert status == 200
        assert state["halted"] is False
        assert state["registers"]["PC"] == 2

        status, state = _post(base, "/api/breakpoint", {"target": "loop", "enabled": False})
        assert status == 200
        assert state["breakpoints"] == []

        status, state = _post(base, "/api/write", {"address": 0x80, "values": [1, 2, 3]})
        assert status == 200
        assert state["memory"][0x80:0x83] == [1, 2, 3]

        status, error = _post(base, "/api/breakpoint", {"target": "nope", "enabled": True})
        assert status == 400
        assert error["ok"] is False
    finally:
        server.shutdown()
        server.server_close()


def test_ide_step_over_a_call():
    server, base = _server()
    source = """\
        LDI A, 1
        CALL sub
        OUT A
        HLT
sub:    LDI A, 2
        RET
"""
    try:
        status, loaded = _post(base, "/api/load", {"source": source})
        assert status == 200
        assert loaded["labels"] == {"sub": 6}

        status, state = _post(base, "/api/step", {"steps": 1, "over": True})
        assert status == 200
        assert state["registers"]["PC"] == 2

        status, state = _post(base, "/api/step", {"steps": 1, "over": True})
        assert status == 200
        assert state["registers"]["A"] == 2
        assert state["registers"]["PC"] == 4
    finally:
        server.shutdown()
        server.server_close()


def test_ide_conditional_breakpoint_watchpoints_and_terminal():
    server, base = _server()
    try:
        status, loaded = _post(base, "/api/load", {"source": ide.DEFAULT_SOURCE})
        assert status == 200
        first = next(line for line in loaded["source_lines"] if line["address"] is not None)
        assert first["address"] == 0

        # Conditional breakpoint: stop at loop only when B has counted down to 3.
        status, state = _post(
            base,
            "/api/breakpoint",
            {"target": "loop", "enabled": True, "condition": "B == 3"},
        )
        assert status == 200
        assert state["breakpoint_list"] == [{"address": 2, "condition": "B == 3"}]
        status, state = _post(base, "/api/run", {"steps": 1000})
        assert status == 200
        assert state["registers"]["PC"] == 2
        assert state["registers"]["B"] == 3

        # Watchpoints log every value change of a register or memory byte.
        source = """\
        LDI A, 0xAB
        LDI B, 0x80
        ST A, [B]
        HLT
"""
        status, state = _post(base, "/api/load", {"source": source})
        assert status == 200
        status, state = _post(base, "/api/watch", {"target": "@0x80", "enabled": True})
        assert status == 200
        status, state = _post(base, "/api/run", {"steps": 1000})
        assert status == 200
        assert state["watch_log"][-1]["target"] == "@0x80"
        assert state["watch_log"][-1]["new"] == 0xAB

        # Simulated UART: queued bytes are visible on port 1.
        terminal = "        IN 1, A\n        OUT 1, A\n        HLT\n"
        status, state = _post(base, "/api/load", {"source": terminal})
        assert status == 200
        status, state = _post(base, "/api/input", {"text": "Z"})
        assert status == 200
        status, state = _post(base, "/api/run", {"steps": 100})
        assert status == 200
        assert state["terminal_text"] == "Z"
        assert state["output"][-1] == {"byte": ord("Z"), "port": 1}

        status, error = _post(base, "/api/watch", {"target": "nope", "enabled": True})
        assert status == 400
        assert error["ok"] is False
    finally:
        server.shutdown()
        server.server_close()


def test_ide_rewind_history_and_assembler_error_line():
    server, base = _server()
    try:
        status, state = _post(base, "/api/load", {"source": ide.DEFAULT_SOURCE})
        assert status == 200
        assert state["history_length"] == 1
        for _ in range(3):
            status, state = _post(base, "/api/step", {"steps": 1})
            assert status == 200
        assert state["history_length"] == 4
        assert state["registers"]["PC"] == 2
        status, rewound = _post(base, "/api/rewind", {})
        assert status == 200
        assert rewound["registers"]["PC"] == 3
        assert rewound["history_length"] == 3

        status, error = _post(base, "/api/load", {"source": "        NOPE A\n"})
        assert status == 400
        assert error["line"] == 1
    finally:
        server.shutdown()
        server.server_close()


def test_ide_tutorial_lessons_and_checker():
    server, base = _server()
    try:
        with urllib.request.urlopen(base + "/api/tutorial", timeout=5) as response:
            payload = json.load(response)
        assert [lesson["id"] for lesson in payload["lessons"]] == [1, 2, 3]
        status, result = _post(
            base,
            "/api/tutorial/check",
            {"id": 1, "source": "        LDI A, 0x2A\n        OUT A\n        HLT\n"},
        )
        assert status == 200
        assert result["ok"] is True
        assert result["output"] == [0x2A]
        status, result = _post(base, "/api/tutorial/check", {"id": 1, "source": "        HLT\n"})
        assert status == 200
        assert result["ok"] is False
    finally:
        server.shutdown()
        server.server_close()
