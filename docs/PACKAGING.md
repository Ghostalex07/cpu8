# Packaging and reproducible builds

The project ships three kinds of artefacts:

1. the source tree (git tag / tarball),
2. the FPGA bitstreams and their SHA-256 files, and
3. the Python tools, which need no packaging beyond the standard library.

## Source tarball

```bash
cd cpu8
make dist
```

`make dist` runs `git archive` on `HEAD` and writes
`build/cpu8-<describe>.tar.gz` plus a `.sha256`. Because it archives `HEAD`,
commit your work first; uncommitted files are intentionally not included. The
prefix inside the archive is `cpu8-<describe>/`, so it unpacks into a clean
directory.

## Release assets

`make release-assets` builds both demos and validates them against the
committed goldens:

```bash
make release-assets
# build/top.bin, build/top_pmod.bin, their .sha256 and build/SHA256SUMS
```

The expected hashes live in `cpu8/fpga/top.bin.sha256` and
`cpu8/fpga/top_pmod.bin.sha256`. A release is reproducible when the pinned
toolchain is used:

- `.github/requirements-fpga.txt` pins the YoWASP Yosys/nextpnr versions used
  for goldens (currently Yosys 0.69 and nextpnr-ice40 0.11).
- `.github/requirements-formal.txt` pins Yosys/SymbiYosys and z3 for proofs.
- `.github/requirements-ci.txt` pins pytest, ruff and Verible.

Do not regenerate goldens with a newer Yosys without re-running
`make fpga-check` for both demos and updating the documented area/timing.

## Python tools

All tools are scripts under `cpu8/tools` and import the shared assembler/ISS
modules directly. They require Python 3.10+ but no third-party packages; this
includes the web IDE, the linker, the console, the benchmark and the profiler.
Test-only dependencies are `pytest` and `ruff` (see
`.github/requirements-ci.txt`).

## CI matrix

`.github/workflows/ci.yml` runs:

- `test` on Ubuntu 22.04 and 24.04 (Verilator matrix),
- `fmt` (Verible), `formal` (SymbiYosys), `fpga` (synthesis + goldens),
- `coverage` (line/branch gates),
- a scheduled long differential fuzz job.

A release is cut only after that matrix is green for the tagged commit.

## Container image and project site

`Dockerfile.dev` builds a development image with the same CI tool pins:

```bash
docker build -f Dockerfile.dev -t cpu8-dev .
docker run --rm -it -v "$PWD:/work" cpu8-dev make verify
```

The static landing page lives in `docs/site/`; preview it locally with
`make site` (or `python3 -m http.server -d docs/site 8080`). It is plain HTML
with no build step, so it can also be published with any static host by
uploading that directory.
