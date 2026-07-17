# Equivalence harness

ASHLAR ships **no unit tests and no numerical fixtures** — its CI is a single
exit-0 smoke test. This directory is the test infrastructure that doesn't exist
upstream and that every acceleration change must pass.

It compares `ashlar-fast` output against a **golden reference** produced by the
pinned, Lazarus-resurrected ASHLAR v1.20.0 container (see
[`../../docs/validation-policy.md`](../../docs/validation-policy.md) for the
tolerances enforced here).

## Two things get compared

1. **Alignment shifts** — the internal registration result
   (`EdgeAligner.positions` / `LayerAligner` offsets) and spanning-tree
   topology. This catches drift in the phase-correlation math *before* it is
   hidden by assembly. Dumped to JSON by `dump_shifts.py`.
2. **Assembled mosaic** — the output OME-TIFF, per-pixel plus container
   structure (pyramid levels, tile size, channel order, OME-XML core metadata).

## Workflow

```bash
# 1. Produce the golden reference once, from the pinned ASHLAR container
python -m tests.equivalence.dump_shifts --engine ashlar \
    $imgs -m 30 -o tests/data/golden/exemplar-001.ome.tif

# 2. Produce the candidate from this rewrite
python -m tests.equivalence.dump_shifts --engine ashlar-fast \
    $imgs -m 30 -o /tmp/exemplar-001.ome.tif

# 3. Compare (non-zero exit on any tolerance violation)
python -m tests.equivalence.compare \
    --golden tests/data/golden/exemplar-001.ome.tif \
    --candidate /tmp/exemplar-001.ome.tif \
    --golden-shifts tests/data/golden/exemplar-001.shifts.json \
    --candidate-shifts /tmp/exemplar-001.shifts.json
```

## Files

- `tolerances.py` — the single source of truth for the numeric thresholds
  (mirrors the validation policy). Import these; do not hardcode.
- `dump_shifts.py` — run a stitch and dump both the OME-TIFF and the shift JSON.
  Skeleton — wire to the reference and the rewrite engines.
- `compare.py` — the comparator: shifts, topology, pixels, container. Skeleton
  with the comparison logic stubbed and clearly marked `TODO`.
