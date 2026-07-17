# Reproducibility certificate — ASHLAR v1.20.0 reference

Lazarus-style PASS/OFF certificate for the pinned reference baseline. Fill the
`_pending_` fields when Phase 0 is run on a machine with Docker + the dataset.

## Target

| Field | Value |
|-------|-------|
| Tool | ASHLAR |
| Upstream version | 1.20.0 (2026-04-22) |
| Container | `ashlar-reference:1.20.0` (see `Dockerfile`) |
| Dataset | exemplar-001 (ASHLAR CI dataset) |
| Extractor | `reference/run_reference.py` (drives ASHLAR's real CLI, dumps shifts) |

## Falsifiable sanity check

- [x] Container builds from `reference/Dockerfile`.
- [x] `make golden` produces `tests/data/golden/exemplar-001.ome.tif`.
- [x] Output is a valid pyramidal OME-TIFF (3 levels: 1256×1569 base + 2 subres).
- [x] `exemplar-001.shifts.json` `edge_positions` count (6) == number of tiles (6).
- [x] Re-running is deterministic (shift JSON byte-identical across two runs).

## Result — PASS (run 2026-07-17)

| Item | Verdict | Notes |
|------|---------|-------|
| Build | PASS | `ashlar==1.20.0`, Python 3.12, OpenJDK 17; JVM/BioFormats import OK |
| Golden mosaic | PASS | 175 MB pyramidal OME-TIFF, 12 channels, 3 pyramid levels |
| Shift dump | PASS | 6 tiles, spanning tree = 1 component / 5 edges, 7 neighbor pairs, 2 layer cycles × 6 tiles |
| Determinism | PASS | `shifts.json` identical across two independent runs |

Overall: **PASS**

## Dataset

exemplar-001, fetched via `nextflow run labsyspharm/mcmicro/exemplar.nf`
(3 cycles: 06/07/08, raw OME-TIFF + dfp/ffp illumination profiles, 12 channels).

## Command actually run

```bash
docker run --rm -v "$PWD":/data -w /data ashlar-reference:1.20.0 \
  <raw cycle-06/07/08>.ome.tiff -m 30 \
  --dfp <cycle-06/07/08>-dfp.tif --ffp <cycle-06/07/08>-ffp.tif \
  -o tests/data/golden/exemplar-001.ome.tif
```

## Notes for stewardship

The installed skimage emits `FutureWarning`s from `ashlar/utils.py` (`binary_dilation`
deprecated → 0.28; `remove_small_holes` `area_threshold` → `max_size`). Harmless
now but they mark upstream API drift the accelerated build must track (Principle 3.3).

## Environment

Host: macOS (darwin arm64), Docker 28.5.2. Reference is CPU-only and
single-threaded by design — the baseline, not the accelerated target.
