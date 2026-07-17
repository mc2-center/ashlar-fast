# Validation policy

Required by rewrites.bio Principle 3.3 — every equivalence claim is
version-scoped. This is the equivalence spec the acceleration must satisfy.

## Equivalence target

ASHLAR is floating-point, so equivalence is **not** byte-for-byte. Named
tolerances against the pinned reference on the same input:

| Output | Tolerance |
|--------|-----------|
| **Tile-position shifts** (`EdgeAligner.positions`, `LayerAligner` offsets) | absolute ≤ **0.1 px** per tile (matches ASHLAR's stated sub-pixel accuracy) |
| **Spanning-tree topology** (`build_spanning_tree` edges per component) | **identical** graph structure |
| **Assembled mosaic pixels** | identical dtype/shape/axis order; per-pixel abs diff ≤ **1 intensity level** (documented per-path where FFT reordering changes rounding) |
| **OME-TIFF container** | identical pyramid level count, tile size, channel order, and OME-XML core metadata |

Out of scope: TIFF software/timestamp tags, temp filenames, log output,
non-deterministic thread ordering in metadata.

## Pinned upstream version(s)

| Upstream ASHLAR | This rewrite | Validated on | Last re-validated |
|-----------------|--------------|--------------|-------------------|
| v1.20.0 (2026-04-22) | v0.0.0-dev | _pending Phase 0_ | — |

## Validation datasets

| Dataset | Source | Why | Notes |
|---------|--------|-----|-------|
| `exemplar-001` | `mcmicro.s3.amazonaws.com` (the dataset ASHLAR CI uses) | small, 3-cycle, reproducible smoke + equivalence baseline | golden reference lives in `tests/data/golden/` |
| _(one real WSI, TBD)_ | HTAN / mcmicro (accession TBD) | multi-cycle whole-slide, exercises memory + real speedup | large; not committed to repo |

## Validation commands

```bash
# Reference (pinned ASHLAR v1.20.0, via Lazarus-resurrected container)
ashlar $imgs -m 30 --dfp $dfp --ffp $ffp -o golden/exemplar-001.ome.tif

# This rewrite (must accept identical flags — drop-in)
ashlar-fast $imgs -m 30 --dfp $dfp --ffp $ffp -o accel/exemplar-001.ome.tif

# Comparison (see tests/equivalence/)
python -m tests.equivalence.compare \
    --golden golden/exemplar-001.ome.tif \
    --candidate accel/exemplar-001.ome.tif \
    --golden-shifts golden/exemplar-001.shifts.json \
    --candidate-shifts accel/exemplar-001.shifts.json
```

## Hardware

| Component | Detail |
|-----------|--------|
| CPU | _TBD_ |
| GPU | _TBD (CUDA capability for cuCIM path)_ |
| RAM | _TBD_ |
| OS | _TBD_ |

Full per-run detail recorded under `docs/benchmarks/` per benchmark.

## Policy for upstream updates

ASHLAR is actively maintained but effectively by a single developer
(jmuhlich) — track its releases closely.

- **Minor releases:** re-validate within **2 weeks**; open a tracking issue on
  release day.
- **Major releases:** treat as a new equivalence target; do not claim
  equivalence until the full harness passes.
- **Patch releases:** spot-check; full re-validation only if release notes
  mention output-affecting or BioFormats changes.

## Reproducibility

Every table entry must be reproducible by a third party using only this
document, the linked datasets, and the pinned versions.
