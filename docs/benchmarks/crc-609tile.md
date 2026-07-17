# Benchmark — CRC whole-slide, 609 tiles, 2 cycles

Real many-tile validation of `ashlar-fast` (Acceleration 1). This is the ASHLAR
paper's own primary benchmark geometry (609 tiles, 21×29 grid).

## Dataset

- **Source:** Synapse syn25826362 ("Human normal colon", `COLNOR69MW2`), 2 cycles.
- **Geometry:** 609 tiles/cycle, 21×29 grid, 1080×1280 px tiles, 0.65 µm/px,
  1 channel/cycle, ~1168 neighbor-graph edges. Mosaic 22063×36282 px.
- **Note:** these files carry malformed OME `TiffData` refs — see
  [`../findings/ome-uuid-sibling-mismatch.md`](../findings/ome-uuid-sibling-mismatch.md).
  Golden generated with cycles isolated so BioFormats reads correct pixels.

## Equivalence — byte-identical

`ashlar-fast` (parallel EdgeAligner **and** LayerAligner) vs corrected stock
ASHLAR v1.20.0 golden, both single-threaded numeric libs:

| Check | Result |
|-------|--------|
| Edge shifts (609 tiles) | **0.0000 px** |
| Layer offsets (cycle 2) | **0.0000 px** |
| Spanning-tree topology | identical (336 edges invalidated in both) |
| Mosaic, 7 pyramid levels × 2 channels | **byte-identical, max abs diff 0** |

### Two bugs the harness caught (why byte-level validation matters)

1. **Thread oversubscription → non-determinism.** 8 process workers each running
   multi-threaded FFT/BLAS thrashed the cores (487 s) *and* varied FFT error
   metrics in low bits, flipping a borderline spanning-tree edge (→700 px). Fixed
   by one thread per worker (`OMP/OPENBLAS/MKL/NUMEXPR_NUM_THREADS=1`) — faster
   *and* deterministic.
2. **Dropped invalidation loop.** A refactor accidentally removed EdgeAligner's
   post-registration `error > max_error → inf` step, so 336 bad edges survived
   and re-rooted whole components (700+ px shifts). Shifts and errors were
   byte-identical; only the *threshold* step was missing. The pixel/shift harness
   flagged it immediately; code review had not.

## Timing (host macOS arm64, Docker `--cpus 8`, warm page cache)

### Registration stage (what Acceleration 1 parallelizes)

Clean serial-vs-parallel in one warm process (`benchmarks/bench_register_all.py`):

| `EdgeAligner.register_all` (1168 edges) | time |
|---|---|
| serial (stock) | 59.9 s |
| parallel (loky, 8 jobs) | **5.65 s** |
| **speedup** | **10.6×** |

Shift cache matches serial exactly.

### End-to-end pipeline (2 cycles, isolated inputs, single-threaded numeric libs)

| ashlar-fast stage added | wall-clock | speedup vs stock |
|---|---|---|
| stock ASHLAR v1.20.0 (serial) | 323 s | — |
| + parallel EdgeAligner | 330 s* | — |
| + parallel LayerAligner + 1-thread workers | 276 s | 1.17× |
| + parallel thumbnails | 214 s | 1.51× |
| + channel-parallel assembly | 148 s | 2.18× |
| + channel-parallel pyramid | **141 s** | **2.30×** |

\* first figure was multi-threaded/cold-cache; the ≥1.17× rows are the clean
single-threaded, warm-cache, same-box comparison.

- **LayerAligner** registration ~65 s → ~6 s. Matters far more at real cycle
  counts: it runs **once per cycle**, so a 40-cycle mcmicro run gets ~40× this
  saving (EdgeAligner runs once).
- **Thumbnails** ~73 s → ~11 s, **byte-identical** (only per-tile read+rescale
  parallelized; blend-paste stays serial and in-order — verified max abs diff 0).
- **Assembly** ~130 s → ~65 s here (2 channels assembled concurrently via a
  threaded, bounded look-ahead feeding the serial `tifffile` writer). The
  blend-paste WITHIN a channel is unchanged → **byte-identical**. Prefetch depth
  auto-scales: `min(cores, channels, ~½·RAM / channel_bytes)` — so a 40-channel
  slide on a many-core box assembles far more concurrently (this 2-channel slide
  caps at 2). Threads (not processes) avoid pickling the 1.6 GB channel arrays.

## Reading — honest Amdahl picture

Registration + thumbnails are ~16 s; assembly overlaps to ~65 s (2 channels).
End-to-end 148 s. What remains still-serial:

| still-serial stage | ~time |
|---|---|
| assembly floor (1 channel = ~65 s; hidden behind concurrency at higher channel counts) | 65 s |
| pyramid generation (`subres_tiles`) | 50 s |
| `compute_threshold` sampling | 6.5 s |
| base compression / write | remainder |

Pyramid generation is now channel-parallel too (byte-identical; each worker uses
its own read handle on the already-written base levels). Small win here (2
channels) but scales with channel count.

At real mcmicro channel counts (12–40) the assembly + pyramid speedups are much
larger than the ~2× seen here (only 2 channels to overlap).

**What still bounds this 2-channel slide (~141 s):**
- assembly floor — one channel's serial per-tile paste (~65 s), overlapped but
  not reduced below the slowest single channel. Beating this needs *intra*-channel
  parallelism (harder: shared array + blend order).
- base-level deflate compression + write — serial inside `tifffile`.
- `compute_threshold` sampling (~6.5 s).

Next targets:
1. **GPU phase correlation** (cuCIM/CuPy) — the phase-correlation core, near
   drop-in for the skimage call (needs a GPU; not available on this box).
2. **intra-channel assembly** — tile the output into non-overlapping write blocks.
3. **compute_threshold** — parallelize the 1000 negative-control FFTs (small).

## Caveats

- Wall-clock across separate cold runs is confounded by OS page cache; the
  numbers above are warm-cache, same box, back-to-back. The **10.6× registration
  figure is the clean, cache-independent result** (both timed in one process).
- Single-node, CPU only. GPU (cuCIM) not yet attempted.

## Reproduce

```bash
# fetch: synapse get syn25826363 ; synapse get syn25826364  -> tests/data/crc/
# isolate cycles (workaround for the OME FileName bug) into tmp/iso1, tmp/iso2
make fast-image
docker run --rm --cpus 8 -v "$PWD":/data -w /data --entrypoint python \
  ashlar-fast:dev /data/benchmarks/bench_register_all.py \
  /data/tests/data/crc/COLNOR69MW2-cycle-1.ome.tif -1
```
