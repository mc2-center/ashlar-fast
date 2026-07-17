# Source-data manifest

Per-claim mapping from every number in `manuscript/manuscript.md` (and the
benchmark docs) to the data, container, and script that produced it. All runs:
macOS arm64 host (12 cores), Docker `--cpus 8`, warm page cache, single-threaded
numeric libs, back-to-back on the same machine.

## Containers

| image | built from | contents |
|-------|-----------|----------|
| `ashlar-reference:1.20.0` | `reference/Dockerfile` | pinned stock ASHLAR v1.20.0 + JDK; entrypoint `reference/run_reference.py` (drives ASHLAR's real CLI, dumps shifts) |
| `ashlar-fast:dev` | `fast/Dockerfile` | reference image + joblib + `ashlar_fast` package |

## Datasets

| dataset | source | shape | fetch |
|---------|--------|-------|-------|
| CRC whole-slide | Synapse syn25826362 (syn25826363, syn25826364) | 609 tiles (21×29), 2 cycles × 1 ch | `synapse get` |
| exemplar-001 | ASHLAR CI dataset | 6 tiles (3×2), 3 cycles × 4 ch + dfp/ffp | `scripts/fetch_exemplar.sh` |

Note: CRC golden must be generated with cycles in separate directories so
BioFormats reads correct pixels (see `docs/findings/ome-uuid-sibling-mismatch.md`).

## Claims → source

| claim (manuscript) | value | how to reproduce |
|--------------------|-------|------------------|
| Equivalence, CRC | 0.0 px shifts, 0 pixel diff, 7 levels | `tests/equivalence/compare.py` golden vs accel |
| Equivalence, exemplar (incl. illumination) | 0.0 px shifts, 0 pixel diff | `tests/equivalence/compare.py` |
| EdgeAligner register speedup | 59.9 s → 5.65 s (10.6×) | `benchmarks/bench_register_all.py <cyc1> -1` |
| Phase-correlation scaling | loky 4.8× @128, 10.0× @512 edges | `benchmarks/scale.py` |
| Stage breakdown | assembly 47%, thumbnails 26%, pyramid 18% | `benchmarks/profile_stages.py` |
| Reader byte-identity vs BioFormats | positions 0.0, pixels identical | `benchmarks/check_reader.py` |
| End-to-end CRC | 323 s → 141 s (2.30×) | `docs/benchmarks/crc-609tile.md` |
| End-to-end exemplar | 13.82 s → 6.70 s (2.06×) | `docs/benchmarks/exemplar-highchannel.md` |
| OME `TiffData` defect | BioFormats reads wrong cycle when sibling present | `docs/findings/ome-uuid-sibling-mismatch.md` |

## Per-benchmark docs

- `docs/benchmarks/crc-609tile.md`: full CRC timing table + Amdahl breakdown.
- `docs/benchmarks/exemplar-highchannel.md`: channel-axis timing + equivalence.
- `docs/benchmarks/edge-registration-scaling.md`: primitive scaling + design rationale.
- `docs/validation-policy.md`: the equivalence tolerances enforced by the harness.
- `reference/REPRODUCE.md`: Phase-0 reference reproducibility certificate.
