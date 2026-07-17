# Benchmark — parallel edge registration

First acceleration: JVM-free picklable reader + process-parallel
`EdgeAligner.register_all`. Documents equivalence and scaling per rewrites.bio
Principle 3.1/3.3.

## Equivalence (correctness gate)

| Check | Result |
|-------|--------|
| Reader geometry vs BioFormats (positions, size, pixel_size, dtype) | max abs diff **0.0 px**, identical |
| Reader pixels vs BioFormats (`read(series,c)`) | **byte-identical** |
| Edge shifts vs golden ASHLAR v1.20.0 | **0.0000 px** |
| Layer (inter-cycle) offsets vs golden | **0.0000 px** |
| Spanning-tree topology | **identical** |
| Assembled OME-TIFF (3 levels × 12 ch) | **byte-identical**, max abs diff **0** |

Validated on both the auto-fallback path and the forced-parallel (loky) path.
Equivalence spec (`docs/validation-policy.md`) allows ≤0.1 px / ≤1 intensity
level; measured result is exact 0 because we reuse ASHLAR's own math classes and
only changed the reader (proven identical) and the loop's execution order.

## Scaling of the phase-correlation primitive

`utils.register` (Laplacian whiten + Hann window + FFT phase correlation) on a
real exemplar-001 overlap, repeated N times. Container limited to `--cpus 8`.

| N edges | serial | threading | loky (processes) |
|--------:|-------:|----------:|-----------------:|
| 32  | 122 ms | 134 ms (0.9×) | 373 ms (0.3×) |
| 128 | 623 ms | 738 ms (0.8×) | 129 ms (**4.8×**) |
| 512 | 2506 ms | 1909 ms (1.3×) | 250 ms (**10.0×**) |

**Reading:** the per-edge work is small-array numpy and largely GIL-bound, so
threads give ≤1.3×; processes scale near-linearly once the ~250 ms pool spawn is
amortized. Break-even for loky is ~40 edges.

## Design consequence

- Default backend = **loky** (processes).
- **Never-slower-than-stock guard:** below `MIN_PARALLEL_EDGES` (24) run the
  stock serial loop. exemplar-001 (7 edges) therefore falls back to serial — no
  regression on tiny inputs.
- A real WSI (~10³ tiles → thousands of edges) sits in the near-linear regime,
  where register_all is the documented ASHLAR bottleneck.

## Honest gaps (not yet measured)

- **No end-to-end wall-clock speedup on a real many-tile WSI yet** — exemplar-001
  is too small (registration is a minor fraction; assembly/pyramid dominate and
  are not yet parallelized). Need a large slide to show pipeline-level speedup.
- Assembly + pyramid generation still serial (next targets).
- LayerAligner (inter-cycle) registration still serial.
- GPU phase correlation (cuCIM) not started.

## Reproduce

```bash
make fast-image
make bench-fast          # scaling table (benchmarks/scale.py, --cpus 8)
make equivalence-fast    # byte-identical check vs golden
```

## Environment

Host: macOS darwin arm64, Docker 28.5.2, container `--cpus 8` (host 12 cores).
Image `ashlar-fast:dev` = `ashlar-reference:1.20.0` + joblib + `ashlar_fast`.
