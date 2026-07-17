# Benchmark — exemplar-001, high-channel / low-tile

Complement to the CRC slide (many-tile, low-channel). exemplar-001 stresses the
**channel** axis: few tiles, many output channels + illumination correction.

## Dataset

- exemplar-001 (ASHLAR CI dataset), 3 cycles × 4 channels = **12 output channels**,
  **6 tiles** (3×2 grid), with per-cycle dfp/ffp illumination profiles.
- Registration is trivial here (6 tiles → below the parallel crossover, so
  ashlar-fast uses the serial EdgeAligner — no regression). The speedup comes
  entirely from **channel-parallel assembly + pyramid**.

## Result (Docker `--cpus 8`, warm cache)

| | wall-clock |
|---|---|
| stock ASHLAR v1.20.0 | 13.82 s |
| ashlar-fast (prefetch depth 12) | **6.70 s** |
| **speedup** | **2.06×** |

Equivalence: **byte-identical** — 0.0 px shifts, 0 pixel diff across all pyramid
levels × 12 channels, including the dfp/ffp illumination-correction path (which
the CRC slide did not exercise).

## Why this matters alongside CRC

| dataset | shape | speedup | dominant lever |
|---|---|---|---|
| CRC (syn25826362) | 609 tiles, 2 ch | 2.30× | tile-parallel registration |
| exemplar-001 | 6 tiles, 12 ch | 2.06× | channel-parallel assembly + pyramid |

The two axes are independent and both are large in real mcmicro runs (~10³ tiles
× 12–40 channels × 20–60 cycles), so the gains compound. This slide confirms the
channel axis scales (prefetch auto-selected all 12 channels) and that the
illumination-correction path stays byte-identical.

## Note

`os.cpu_count()` reports the host core count (12), not the `--cpus 8` cgroup
quota, so `_auto_prefetch` chose 12; the quota still throttles actual concurrency.
Harmless here (prefetch is a memory bound, not a correctness knob); a future
refinement could read the cgroup CPU quota.
