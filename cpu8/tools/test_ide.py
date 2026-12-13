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
