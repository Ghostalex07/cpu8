#!/usr/bin/env python3
"""Guided, checkable lessons for cpu8.

Every lesson has a short prompt, a starter source and a reference solution.
``check`` assembles the submitted source, runs it on the ISS and compares the
bytes written to the output ports with the expected values.  The same data
feeds the web IDE's lesson panel, so the CLI and the browser stay in sync.

Usage::

    python3 tools/tutorial.py list
    python3 tools/tutorial.py show 1
    python3 tools/tutorial.py solution 1
    python3 tools/tutorial.py check 1 my_answer.asm
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from asm.assembler import AssemblerError, ensamblar  # noqa: E402
from tools.iss import ISS  # noqa: E402

PROGRAMS = ROOT / "programs"

LESSONS: list[dict] = [
    {
        "id": 1,
        "title": "Light the output",
        "prompt": (
            "Load the value 0x2A into A and write it to output port 0, then halt. "
            "The port is the only way the outside world sees the CPU."
        ),
        "starter": "; lesson 1: write 0x2A to port 0\n        HLT\n",
        "solution": "        LDI A, 0x2A\n        OUT A\n        HLT\n",
        "expected": [0x2A],
    },
    {
        "id": 2,
        "title": "Counted loop",
        "prompt": (
            "Print 3, 2, 1 on port 0 using B as the counter. DJNZ decrements B and "
            "jumps while it is non-zero, so the loop needs only two instructions."
        ),
        "starter": "; lesson 2: count down from 3\n        HLT\n",
        "solution": ("        LDI B, 3\nloop:   OUT B\n        DJNZ loop\n        HLT\n"),
        "expected": [3, 2, 1],
    },
    {
        "id": 3,
        "title": "Call the maths library",
        "prompt": (
            "Compute 6 × 7 with mul8 from lib/math.inc (A = low byte, B = high byte) "
            "and print the low byte on port 0.  End with HLT."
        ),
        "starter": (
            '; lesson 3: 6 * 7 with lib/math.inc\n        .include "lib/math.inc"\n        HLT\n'
        ),
        "solution": (
            "        LDI A, 6\n"
            "        LDI B, 7\n"
            "        CALL mul8\n"
            "        OUT A\n"
            "        HLT\n"
            '        .include "lib/math.inc"\n'
        ),
        "expected": [6 * 7],
    },
]


def get(lesson_id: int) -> dict:
    for lesson in LESSONS:
        if lesson["id"] == lesson_id:
            return lesson
    raise ValueError(f"unknown lesson {lesson_id}")


def check(lesson_id: int, source: str, *, max_steps: int = 20_000) -> dict:
    """Assembles and runs ``source``; compares the port-0 bytes with the lesson."""
    lesson = get(lesson_id)
    try:
        data, _labels, _listing = ensamblar(source, base_dir=str(PROGRAMS))
    except AssemblerError as exc:
        return {"ok": False, "error": f"assembly failed: {exc}"}
    cpu = ISS(data)
    cpu.run(max_steps=max_steps)
    if not cpu.halted:
        return {
            "ok": False,
            "error": f"program did not halt within {max_steps} instructions",
            "output": [byte for byte, _port in cpu.outs],
        }
    output = [byte for byte, port in cpu.outs if port == 0]
    expected = lesson["expected"]
    return {
        "ok": output == expected,
        "output": output,
        "expected": expected,
        "error": "" if output == expected else "output does not match the lesson",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="guided cpu8 lessons")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="list the lessons")
    show = sub.add_parser("show", help="print a lesson prompt and starter")
    show.add_argument("id", type=int)
    solution = sub.add_parser("solution", help="print the reference solution")
    solution.add_argument("id", type=int)
    check_cmd = sub.add_parser("check", help="assemble and check an answer")
    check_cmd.add_argument("id", type=int)
    check_cmd.add_argument("file", type=Path)
    args = parser.parse_args(argv)

    if args.command == "list":
        for lesson in LESSONS:
            print(f"{lesson['id']}. {lesson['title']}")
        return 0
    if args.command == "show":
        lesson = get(args.id)
        print(f"{lesson['id']}. {lesson['title']}\n\n{lesson['prompt']}\n")
        print(lesson["starter"])
        return 0
    if args.command == "solution":
        print(get(args.id)["solution"])
        return 0
    try:
        source = args.file.read_text(encoding="utf-8-sig")
    except OSError as exc:
        print(f"tutorial: {exc}", file=sys.stderr)
        return 1
    result = check(args.id, source)
    if result["ok"]:
        print(f"lesson {args.id}: OK — output {result['output']}")
        return 0
    print(
        f"lesson {args.id}: FAIL — {result['error']}; "
        f"output {result.get('output')} expected {result.get('expected')}",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
