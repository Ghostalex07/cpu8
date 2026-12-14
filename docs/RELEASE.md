# Release process

This page documents the release assets, how to rebuild and verify them, and the
checklist used for a tagged CPU8 release. The first numbered release was
`v1.0.0`; `v1.0.1` added the Pmod hardware demo and the
reproducible-bitstream check; `v1.0.2` adds the IN wait state, tighter timing,
the branch coverage budget and the wrapper tests; `v1.1.0` adds the UART
console, the I/O bus and the programmable timer on the FPGA; `v1.2.0` adds the
DMA block-copy instruction, the bit-immediate instructions, assembler
macros/includes, the mini monitor, standalone SPI/watchdog/I2C peripherals and
the formal proofs for the timer, UART transmitter and DMA; `v1.3.0` adds the
serial loader and host console, the cycle benchmark, and shares the millisecond
prescaler between the timer and the watchdog to free FPGA area; `v1.4.0` adds
memory readback (`R`/`console dump`) and a formal proof of the watchdog;
`v1.5.0` adds console verification (`load --verify`, `verify`, `peek`), the
instruction profiler, the reusable assembly library (`mem.inc`, `uart_tx.inc`,
`uart_rx.inc`), assembler symbol tables and the console/tooling guides. It
kept the same bitstreams as `v1.4.0` because those were host-side changes;
`v1.6.0` adds the `DJNZ` counted-loop instruction, so the FPGA design and its
bitstreams change; `v1.7.0` adds the local web IDE (`make ide`), a host-side
tool that keeps the same bitstreams as `v1.6.0`; `v1.8.0` grows the IDE into a
full debugger (cycles, breakpoints, step-over, call stack and memory editing),
adds the source-level multi-file linker (`make link`), a timer/watchdog
integration proof and the tutorial/packaging guides, again with the same
bitstreams as `v1.6.0`; `v1.9.0` adds IDE 3.0 (conditional breakpoints,
watchpoints, UART terminal and session files), linker interfaces
(`.global`/`.extern`), the string/console runtime library, invariant fuzzing
and a reorganised documentation index, keeping the same bitstreams as
`v1.6.0`; `v2.0.0` adds IDE 4.0 (rewind/history and source-level errors),
conditional assembly (`.if`/`.ifdef`/`.rept`), the math runtime
(`mul8`/`div8`/`delay`), `make verify`, a static project site and a development
container; `v2.1.0` adds an interactive tutorial (`make tutorial` and the IDE
Guided lesson panel) and an execution timeline with rewind. It is still a
host-side release with the same bitstreams as `v1.6.0`.

## Assets

| Asset | Program | Size | SHA-256 |
|---|---|---|---|
| `top.bin` | `countdown` (default demo) | 32,220 B | `0afda38659ff84317ce5c91fff5479ec5639146f07175336a950405b36076d3c` |
| `top_pmod.bin` | `pmod` (endless Pmod loop) | 32,220 B | `409c04f23fc7eb3189b68198f462bda5488b8825a8d5a9f1b2ce44870a81e7cc` |

Each bitstream has a matching `.sha256` file. `SHA256SUMS` contains both lines
and can be checked in one command.

`fibonacci.asm` and `euclid.asm` are **not** release bitstreams: they halt, and
the FPGA top turns all LEDs on after `HLT`, so the final value would not be
visible. They remain simulation programs covered by the normal regression.

## Build

From `cpu8/`:

```bash
make release-assets
```

This target:

1. assembles and synthesizes `programs/pmod.asm` → `build/top_pmod.bin`;
2. assembles and synthesizes `programs/countdown.asm` → `build/top.bin`;
3. writes `top.bin.sha256`, `top_pmod.bin.sha256` and `SHA256SUMS` in `build/`.

`countdown` is built last on purpose: `build/top.bin` is the default demo and
must match the committed golden hash in `cpu8/fpga/top.bin.sha256`.

The bitstream depends on the exact RTL, the assembled program image and the
pinned toolchain (yosys 0.69 / nextpnr 0.11 from the YoWASP wheels). Do not
publish a bitstream built with a different toolchain unless the golden hash and
the area/timing report are updated deliberately.

## Verify

From `cpu8/build/`:

```bash
sha256sum -c top.bin.sha256
sha256sum -c top_pmod.bin.sha256
sha256sum -c SHA256SUMS
sha256sum -c ../fpga/top.bin.sha256
```

From a directory with the downloaded release files:

```bash
sha256sum -c SHA256SUMS
```

The CI `fpga` job also runs `sha256sum -c ../fpga/top.bin.sha256` after
`tools/fpga_report.py`, so a pushed commit that changes the countdown bitstream
fails even if it still fits and meets timing.

## Release checklist

1. Start from a clean `main`:
   ```bash
   git status --short          # must be empty
   git pull --ff-only
   ```
2. Run the full verification:
   ```bash
   cd cpu8
   make check
   make fmt-check
   make formal
   make coverage
   make fpga-check
   make fpga-repro
   make fpga-repro FPGA_PROG=pmod
   ```
3. Build the assets and verify them:
   ```bash
   make release-assets
   cd build
   sha256sum -c top.bin.sha256
   sha256sum -c top_pmod.bin.sha256
   sha256sum -c SHA256SUMS
   sha256sum -c ../fpga/top.bin.sha256
   ```
4. Update `CHANGELOG.md`, `README.md` and, if the assets or hashes changed,
   `docs/RELEASE.md`, `docs/FPGA.md` and `cpu8/fpga/top.bin.sha256`.
5. Commit and push `main`.
6. Create an **annotated** tag and push it:
   ```bash
   git tag -a v2.1.0 -m "cpu8 v2.1.0: interactive tutorial and IDE timeline"
   git push origin main
   git push origin v2.1.0
   ```
7. Create the GitHub release with the assets:
   ```bash
   gh release create v2.1.0 \
     --title "cpu8 v2.1.0" \
     --notes-file /tmp/cpu8-v2.1.0-notes.md \
     cpu8/build/top.bin \
     cpu8/build/top.bin.sha256 \
     cpu8/build/top_pmod.bin \
     cpu8/build/top_pmod.bin.sha256 \
     cpu8/build/SHA256SUMS
   ```
   Mark it as the latest release unless it is a pre-release.
8. Download the published assets into a fresh directory and run
   `sha256sum -c SHA256SUMS` again.
9. Check the CI run for the tagged commit: `test`, `fmt`, `formal`, `fpga` and
   `coverage` must be green. `difftest-long` is expected to be skipped on a
   push; it runs on schedule or manual dispatch.

## Versioning

CPU8 uses semantic versioning for the project and the release assets:

- **patch** (`v1.0.2`): verification, tooling, documentation, bug fixes or a
  new demo; the ISA and the memory map do not change. A rebuilt default
  bitstream is allowed when an RTL fix changes synthesis, and its hashes are
  updated with the release;
- **minor** (`v1.1.0`): new instructions, new I/O features that change the
  programming model, or a memory-map change;
- **major** (`v2.0.0`): incompatible ISA or memory-map changes.

The bitstream hashes in this table are the golden reference for the current RTL
and toolchain. If a release changes them, update `cpu8/fpga/top.bin.sha256`,
`cpu8/fpga/top_pmod.bin.sha256` and the asset table together.

## Signing

The project currently publishes **checksums only**; no GPG or minisign key is
used. Do not invent or reuse a key you do not control. If signing is added
later, document the public key, the exact command and the verification steps in
this file, and attach the signature next to each asset.

## CI and artifacts

The `fpga` job uploads the countdown bitstream as the `fpga-bitstream` artifact
(30 days). The artifact is convenient for inspection, but the release assets are
built from the tagged commit and verified against the committed hash; do not
publish an artifact whose hash differs from `top.bin.sha256`.

The `coverage` job publishes the annotated Verilator report, and the `test` job
runs the full suite including `top_tb` and `top_pmod_tb`. The formatter, FPGA and
formal dependency pins are deliberately ignored by Dependabot; bump them by
hand with the corresponding checks.
