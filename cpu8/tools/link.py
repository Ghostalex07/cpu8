#!/usr/bin/env python3
"""Source-level linker for multi-file cpu8 programs.

The assembler already understands ``.include``, ``.macro`` and ``.org``; this
tool joins several top-level ``.asm`` modules into one source before assembling
them, so labels are global and cross-module ``CALL``/jumps resolve.  It is a
source linker, not a relocatable object linker: every module sees the same
address space and each module's own ``.org``/``.include`` paths still work.

Usage::

    python3 tools/link.py main.asm helpers.asm -o build/app.hex \
        --map build/app.map --listing build/app.lst
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from asm.assembler import (  # noqa: E402
    AssemblerError,
    _preprocesar,
    ensamblar,
    formatear_listado,
)


def link(
    sources: list[Path], *, base_dir: Path | None = None
) -> tuple[list[int], dict[str, int], list[tuple[int, list[int], str]]]:
    """Preprocesses each module in its own directory and assembles the union."""
    if not sources:
        raise ValueError("at least one source file is required")
    if base_dir is None:
        base_dir = Path.cwd()
    chunks = []
    for source in sources:
        try:
            text = source.read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise ValueError(f"cannot read '{source}': {exc}") from exc
        # Resolve this module's .include paths relative to the module itself.
        chunks.append(_preprocesar(text, str(source.parent)))
    joined = "\n".join(chunks)
    return ensamblar(joined, base_dir=str(base_dir))


def _write_hex(path: Path, data: list[int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(f"{byte:02X}" for byte in data) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="link several cpu8 .asm modules")
    parser.add_argument("sources", nargs="+", type=Path, help=".asm modules")
    parser.add_argument("-o", "--output", required=True, type=Path, help="output .hex")
    parser.add_argument("--map", type=Path, help="write NAME=0xADDR symbols")
    parser.add_argument("--listing", type=Path, help="write an address/bytes listing")
    parser.add_argument("--base-dir", type=Path, help="base for relative includes")
    args = parser.parse_args(argv)

    try:
        data, labels, listing = link(args.sources, base_dir=args.base_dir)
    except (AssemblerError, ValueError) as exc:
        print(f"link: {exc}", file=sys.stderr)
        return 1

    _write_hex(args.output, data)
    if args.map:
        args.map.parent.mkdir(parents=True, exist_ok=True)
        args.map.write_text(
            "".join(
                f"{name}=0x{address:02X}\n"
                for name, address in sorted(labels.items(), key=lambda item: item[1])
            ),
            encoding="utf-8",
        )
    if args.listing:
        args.listing.parent.mkdir(parents=True, exist_ok=True)
        args.listing.write_text(formatear_listado(listing) + "\n", encoding="utf-8")

    print(
        f"link: {len(args.sources)} modules, {len(data)} bytes, "
        f"{len(labels)} labels -> {args.output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
