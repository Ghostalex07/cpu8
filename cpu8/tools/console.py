#!/usr/bin/env python3
"""Host-side console for the cpu8 serial monitor and loader.

The firmware ``programs/monitor.asm`` speaks a tiny binary protocol over the
iCEstick UART (115200 8N1):

* ``H`` prints a help line.
* ``L origin len <data>`` writes ``len`` bytes at ``origin`` and answers ``K``
  or ``E``.
* ``R origin len`` sends ``len`` bytes from ``origin`` with no terminator.
* ``G origin`` jumps to a loaded image.

The monitor occupies 0x00..0xAF and the stack starts at 0xF0 and grows down,
so loadable images must fit in 0xB0..0xDF; 0xE0..0xEF are left as stack
headroom for the monitor and the loaded program.  Use ``--origin 0xB0`` (the default)
for programs assembled with ``.org 0x00B0``.

This module only needs the standard library: no pyserial.  Run it with
``make console`` or directly::

    python3 tools/console.py monitor --port /dev/ttyUSB1
    python3 tools/console.py load programs/anditest.hex --origin 0xB0 --verify
    python3 tools/console.py verify programs/anditest.hex --origin 0xB0
    python3 tools/console.py peek 0xB0 --port /dev/ttyUSB1
    python3 tools/console.py dump --origin 0xB0 --length 16
    python3 tools/console.py run --origin 0xB0

Press Ctrl-] to leave ``monitor`` mode.
"""

from __future__ import annotations

import argparse
import os
import select
import sys
import termios
import tty
from pathlib import Path

LOAD_MIN = 0xB0
LOAD_MAX_END = 0xE0
DEFAULT_BAUD = 115200
DEFAULT_PORT = "/dev/ttyUSB1"
EXIT_MONITOR = 0x1D  # Ctrl-]


class ProtocolError(RuntimeError):
    """Raised when the monitor rejects an image or does not answer."""


def parse_hex_file(path: Path) -> bytes:
    """Parse the assembler's one-byte-per-line hexadecimal format."""
    data = bytearray()
    for lineno, raw in enumerate(path.read_text().splitlines(), 1):
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue
        try:
            value = int(line, 16)
        except ValueError as exc:
            raise ValueError(f"{path}:{lineno}: not a hex byte: {raw!r}") from exc
        if not 0 <= value <= 0xFF:
            raise ValueError(f"{path}:{lineno}: byte out of range: {raw!r}")
        data.append(value)
    if not data:
        raise ValueError(f"{path}: empty image")
    return bytes(data)


def normalize_image(origin: int, data: bytes) -> bytes:
    """Drop the leading padding of an image assembled with ``.org origin``.

    The assembler emits bytes from address 0, filling the gap up to ``.org``
    with zeros.  When every byte below ``origin`` is zero, that prefix is
    padding and the caller wants the code that starts at ``origin``.
    """
    if origin > 0 and len(data) > origin and not any(data[:origin]):
        return data[origin:]
    return data


def check_image(origin: int, data: bytes) -> None:
    """Validate a loadable image against the monitor's memory map."""
    if not 0 <= origin <= 0xFF:
        raise ValueError(f"origin out of range: {origin:#x}")
    if not data:
        raise ValueError("image is empty")
    if len(data) > 0xFF:
        raise ValueError(f"image is too large for one frame: {len(data)} bytes")
    if origin < LOAD_MIN:
        raise ValueError(f"origin {origin:#04x} overlaps the monitor (min {LOAD_MIN:#04x})")
    end = origin + len(data)
    if end > LOAD_MAX_END:
        raise ValueError(f"image ends at {end:#04x}, past the stack (max {LOAD_MAX_END:#04x})")


def load_frame(origin: int, data: bytes) -> bytes:
    """Build the ``L`` command frame for the firmware."""
    check_image(origin, data)
    return bytes([ord("L"), origin, len(data)]) + data


def run_frame(origin: int) -> bytes:
    if not LOAD_MIN <= origin < LOAD_MAX_END:
        raise ValueError(f"origin must be in {LOAD_MIN:#04x}..{LOAD_MAX_END - 1:#04x}")
    return bytes([ord("G"), origin])


def read_frame(origin: int, length: int) -> bytes:
    """Build the ``R`` command frame for a memory readback."""
    if not 0 <= origin <= 0xFF:
        raise ValueError(f"origin out of range: {origin:#x}")
    if not 1 <= length <= 0xFF:
        raise ValueError(f"length must be 1..255: {length}")
    if origin + length > 0x100:
        raise ValueError(f"read ends at {origin + length:#04x}, past the 256-byte memory")
    return bytes([ord("R"), origin, length])


def verify_image(origin: int, expected: bytes, actual: bytes) -> None:
    """Compare a readback against the image that should be in memory."""
    if len(expected) != len(actual):
        raise ProtocolError(
            f"readback length mismatch at {origin:#04x}: "
            f"expected {len(expected)} bytes, got {len(actual)}"
        )
    for offset, (want, got) in enumerate(zip(expected, actual, strict=True)):
        if want != got:
            raise ProtocolError(
                f"readback mismatch at {origin + offset:#04x}: expected {want:02x}, got {got:02x}"
            )


def read_memory(port: SerialPort, origin: int, length: int, timeout: float) -> bytes:
    """Send an ``R`` frame and return the raw bytes."""
    port.write(read_frame(origin, length))
    return port.read_exact(length, timeout)


class SerialPort:
    """Minimal raw serial port on top of termios (no external dependency)."""

    def __init__(self, port: str, baud: int = DEFAULT_BAUD) -> None:
        self.port = port
        self.baud = baud
        self.fd = -1
        self._saved: list[list[int]] | None = None

    def __enter__(self) -> SerialPort:
        speed = getattr(termios, f"B{self.baud}", None)
        if speed is None:
            raise ValueError(f"unsupported baud rate: {self.baud}")
        self.fd = os.open(self.port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        self._saved = termios.tcgetattr(self.fd)
        attrs = termios.tcgetattr(self.fd)
        attrs[0] &= ~(
            termios.IGNBRK
            | termios.BRKINT
            | termios.PARMRK
            | termios.ISTRIP
            | termios.INLCR
            | termios.IGNCR
            | termios.ICRNL
            | termios.IXON
        )
        attrs[1] &= ~termios.OPOST
        attrs[2] &= ~(termios.CSIZE | termios.PARENB)
        attrs[2] |= termios.CS8 | termios.CREAD | termios.CLOCAL
        attrs[3] &= ~(
            termios.ECHO | termios.ECHONL | termios.ICANON | termios.ISIG | termios.IEXTEN
        )
        attrs[4] = speed
        attrs[5] = speed
        termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
        termios.tcflush(self.fd, termios.TCIFLUSH)
        return self

    def __exit__(self, *exc: object) -> None:
        if self.fd >= 0:
            if self._saved is not None:
                termios.tcsetattr(self.fd, termios.TCSANOW, self._saved)
            os.close(self.fd)
            self.fd = -1

    def write(self, data: bytes) -> None:
        view = memoryview(data)
        while view:
            written = os.write(self.fd, view)
            view = view[written:]

    def read_exact(self, count: int, timeout: float = 2.0) -> bytes:
        out = bytearray()
        while len(out) < count:
            ready, _, _ = select.select([self.fd], [], [], timeout)
            if not ready:
                raise ProtocolError(f"timeout waiting for {count} bytes (got {len(out)}: {out!r})")
            chunk = os.read(self.fd, count - len(out))
            if chunk:
                out.extend(chunk)
        return bytes(out)

    def monitor(self) -> None:
        """Raw passthrough until Ctrl-]."""
        stdin = sys.stdin.fileno()
        saved = termios.tcgetattr(stdin)
        tty.setraw(stdin)
        print("monitor: connected (Ctrl-] to exit)", file=sys.stderr)
        try:
            while True:
                ready, _, _ = select.select([stdin, self.fd], [], [])
                if stdin in ready:
                    data = os.read(stdin, 256)
                    if EXIT_MONITOR in data:
                        data = data.split(bytes([EXIT_MONITOR]), 1)[0]
                        if data:
                            self.write(data)
                        break
                    self.write(data)
                if self.fd in ready:
                    data = os.read(self.fd, 256)
                    if data:
                        os.write(sys.stdout.fileno(), data)
                        sys.stdout.flush()
        finally:
            termios.tcsetattr(stdin, termios.TCSANOW, saved)


def cmd_monitor(args: argparse.Namespace) -> int:
    with SerialPort(args.port, args.baud) as port:
        port.monitor()
    return 0


def cmd_load(args: argparse.Namespace) -> int:
    data = normalize_image(args.origin, parse_hex_file(Path(args.hexfile)))
    frame = load_frame(args.origin, data)
    with SerialPort(args.port, args.baud) as port:
        port.write(frame)
        reply = port.read_exact(1, args.timeout)
        if reply != b"K":
            raise ProtocolError(f"monitor rejected the image (reply {reply!r})")
        if args.verify:
            verify_image(args.origin, data, read_memory(port, args.origin, len(data), args.timeout))
    suffix = " and verified" if args.verify else ""
    print(f"loaded {len(data)} bytes at {args.origin:#04x}{suffix}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    data = normalize_image(args.origin, parse_hex_file(Path(args.hexfile)))
    check_image(args.origin, data)
    with SerialPort(args.port, args.baud) as port:
        verify_image(args.origin, data, read_memory(port, args.origin, len(data), args.timeout))
    print(f"verified {len(data)} bytes at {args.origin:#04x}")
    return 0


def cmd_peek(args: argparse.Namespace) -> int:
    with SerialPort(args.port, args.baud) as port:
        (value,) = read_memory(port, args.address, 1, args.timeout)
    text = chr(value) if 32 <= value < 127 else "."
    print(f"{args.address:04x}: {value:02x}  {value:3d}  '{text}'")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    with SerialPort(args.port, args.baud) as port:
        port.write(run_frame(args.origin))
    print(f"started at {args.origin:#04x}")
    return 0


def cmd_dump(args: argparse.Namespace) -> int:
    with SerialPort(args.port, args.baud) as port:
        data = read_memory(port, args.origin, args.length, args.timeout)
    for offset in range(0, len(data), 16):
        chunk = data[offset : offset + 16]
        hexpart = " ".join(f"{byte:02x}" for byte in chunk)
        text = "".join(chr(byte) if 32 <= byte < 127 else "." for byte in chunk)
        print(f"{args.origin + offset:04x}: {hexpart:<47}  {text}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="cpu8 serial monitor console")
    parser.add_argument(
        "--port", default=DEFAULT_PORT, help=f"serial device (default {DEFAULT_PORT})"
    )
    parser.add_argument(
        "--baud", type=int, default=DEFAULT_BAUD, help=f"baud rate (default {DEFAULT_BAUD})"
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=2.0,
        help="seconds to wait for each monitor reply (default 2.0)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    monitor = sub.add_parser("monitor", help="interactive raw console")
    monitor.set_defaults(func=cmd_monitor)

    load = sub.add_parser("load", help="upload a .hex image")
    load.add_argument("hexfile")
    load.add_argument("--origin", type=lambda s: int(s, 0), default=LOAD_MIN)
    load.add_argument("--verify", action="store_true", help="read the image back and compare it")
    load.set_defaults(func=cmd_load)

    verify = sub.add_parser("verify", help="compare memory with a .hex image")
    verify.add_argument("hexfile")
    verify.add_argument("--origin", type=lambda s: int(s, 0), default=LOAD_MIN)
    verify.set_defaults(func=cmd_verify)

    peek = sub.add_parser("peek", help="print one memory byte")
    peek.add_argument("address", type=lambda s: int(s, 0))
    peek.set_defaults(func=cmd_peek)

    run = sub.add_parser("run", help="jump to a loaded image")
    run.add_argument("--origin", type=lambda s: int(s, 0), default=LOAD_MIN)
    run.set_defaults(func=cmd_run)

    dump = sub.add_parser("dump", help="read memory back from the monitor")
    dump.add_argument("--origin", type=lambda s: int(s, 0), default=LOAD_MIN)
    dump.add_argument("--length", type=lambda s: int(s, 0), required=True)
    dump.set_defaults(func=cmd_dump)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError, ProtocolError) as exc:
        print(f"console: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
