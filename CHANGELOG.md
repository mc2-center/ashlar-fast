# Changelog

All notable changes to `ashlar-fast` are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/). Versioning: [SemVer](https://semver.org/).

## [Unreleased]

### Acceleration 1: JVM-free reader + parallel edge registration (2026-07-17)
- `ashlar_fast/reader.py`: `TifffileReader`/`TifffileMetadata`: picklable, JVM-free OME-TIFF reader. **Byte-identical to BioFormats** (tile positions max diff 0.0 px, pixels identical); thread-local handles for safe concurrent reads.
- `ashlar_fast/aligner.py`: `ParallelEdgeAligner`: process-parallel `register_all`, reusing stock ASHLAR `register_pair` so results are identical. Never-slower-than-stock guard (serial below 24 edges).
- `ashlar_fast/run.py`: `ashlar-fast` CLI mirroring ASHLAR's `process_single`; reuses stock LayerAligner/Mosaic/PyramidWriter.
- `fast/Dockerfile`, `pyproject.toml`, `benchmarks/` (reader check + scaling), Makefile `fast-image`/`equivalence-fast`/`bench-fast`.
- **Validated:** accelerated output byte-identical to the golden ASHLAR v1.20.0 mosaic (0 pixel diff across 3 pyramid levels × 12 channels; 0.0 px shift diff; identical spanning tree), on both fallback and forced-parallel paths.
- **Measured scaling:** phase-correlation primitive on 8 cores: loky **4.8× @128 edges, 10.0× @512 edges** (threads ≤1.3×, GIL-bound). See `docs/benchmarks/edge-registration-scaling.md`.

### Validated on a real 609-tile whole-slide (CRC, syn25826362)
- **`register_all` 10.6×** on 8 cores (59.9 s → 5.65 s, 1168 edges), shifts exact-match. Required a worker refactor: dispatch cheap params + build one lightweight aligner per process instead of pickling the full aligner per task (1.74× → 10.6×).
- **End-to-end 1.19×** (393 s → 330 s): Amdahl-limited: registration is ~15% of the pipeline; `compute_threshold`, LayerAligner, assembly, pyramid still serial (next targets). See `docs/benchmarks/crc-609tile.md`.
- Output **byte-identical** to corrected stock ASHLAR (0 pixel diff across 7 pyramid levels × 2 channels).
- Made the equivalence pixel comparator WSI-safe (streams row-blocks; earlier version OOM'd casting a full level to int64).

### Finding (verified): OME `TiffData` FileName mismatch silently swaps cycles
- The CRC files have off-by-one `<TiffData FileName=...>` refs; BioFormats reads the wrong sibling cycle when co-located, corrupting stock ASHLAR's cycle-2 registration. tifffile (accel) reads correctly regardless. Full writeup + reproduction: `docs/findings/ome-uuid-sibling-mismatch.md`. Candidate for a human-written upstream/data-producer report (Principle 4.4).

### Acceleration 2: parallel LayerAligner + single-threaded workers (2026-07-17)
- `ParallelLayerAligner`: parallelizes inter-cycle `register_all` via a shim that binds ASHLAR's real `register`/`overlap`/`intersection` (no reimplementation). LayerAligner runs once per cycle, so this dominates at real mcmicro cycle counts (20–60). ~65 s → ~6 s on the 609-tile slide.
- **One thread per worker** (`OMP/OPENBLAS/MKL/NUMEXPR_NUM_THREADS=1` in both images): fixes process×thread oversubscription (487 s → 276 s) and makes per-edge FFT error metrics deterministic.
- **End-to-end 1.17×** (323 s → 276 s), still byte-identical to golden. Remaining time is assembly (47%) + pyramid (18%) + thumbnails (26%): the next targets. See `docs/benchmarks/crc-609tile.md`.

### Acceleration 3: parallel thumbnails (2026-07-17)
- `ashlar_fast/thumbnail.py` + `make_thumbnail` overrides on both parallel aligners: parallelize the per-tile read+rescale, keep the blend-paste serial/in-order → **byte-identical** thumbnail (verified max abs diff 0), so coarse-align offset is unchanged.
- Thumbnails ~73 s → ~11 s. **End-to-end now 1.51×** (323 s → 214 s), still byte-identical to golden (0 pixel diff, 7 levels). Remaining serial: assembly (130 s) + pyramid (50 s). See `docs/benchmarks/crc-609tile.md`.
- Confirmed thumbnails are internal-only (fed to `calculate_cycle_offset`), never written, not consumed downstream in mcmicro: so parallelizing (not skipping) preserves drop-in equivalence.

### Acceleration 4: channel-parallel assembly (2026-07-17)
- `ashlar_fast/writer.py` `ParallelPyramidWriter`: assembles multiple output channels concurrently in a bounded look-ahead (threads, so 1.6 GB channel arrays aren't pickled) feeding the serial `tifffile` writer. Blend-paste within a channel unchanged → **byte-identical** (verified 0 pixel diff, 7 levels).
- Assembly ~130 s → ~65 s here (2 channels); scales with channel count at real mcmicro sizes (12–40 channels).
- **Adaptive prefetch depth** = `min(cores, channels, ~½·RAM/channel_bytes)` (detects cgroup/host RAM), overridable via `--max-prefetch`. Uses all available cores/RAM rather than a fixed cap.
- **End-to-end 2.18×** (323 s → 148 s) on the 609-tile CRC slide, byte-identical. Remaining serial: pyramid generation (50 s), compute_threshold (6.5 s). See `docs/benchmarks/crc-609tile.md`.

### Acceleration 5: channel-parallel pyramid generation (2026-07-17)
- `ParallelPyramidWriter.subres_tiles`: downsamples pyramid levels across channels concurrently (each worker opens its own read handle on the already-written base levels). Same per-tile `downscale_local_mean` on the same regions → **byte-identical** (0 pixel diff, 7 levels).
- **End-to-end 2.30×** (323 s → 141 s) on the 609-tile CRC slide. Small win at 2 channels; scales with channel count.
- Remaining serial: assembly floor (~65 s, one channel), base deflate compression/write (in tifffile), compute_threshold (~6.5 s). Next: GPU (cuCIM) phase correlation; intra-channel assembly.

### CLI parity + fail-loud: drop-in compatibility (Principle 4.2) (2026-07-17)
- `ashlar_fast/run.py` now mirrors ASHLAR v1.20.0's CLI flag-for-flag: same flag names/defaults, identical output/pyramid detection (`-o` .ome.tif vs `{cycle}/{channel}` .tif, `-f`), illumination-profile expansion, `--flip-x/-y`, `--flip-mosaic-x/-y`, `--output-channels`, `--stitch-alpha`, `--maximum-error`, `-q/--quiet`, `--version`.
- Both output modes supported: accelerated pyramidal OME-TIFF, and flat per-(cycle,channel) TIFF via stock `reg.TiffListWriter` (serial; this acceleration targets the pyramid path).
- **Fail loud** on unsupported paths: `--plates` and `--barrel-correction` are rejected with a clear message (not silently ignored); non-OME-TIFF inputs are rejected by the reader.
- Shift dump moved behind a hidden `--dump-shifts` so default CLI is a clean drop-in (no sidecar files). Rewritten CLI verified **byte-identical** to golden on the CRC slide.

### Validated on the complementary axis: exemplar-001 (6 tiles, 12 channels)
- High-channel / low-tile scenario: stock 13.82 s → accel 6.70 s = **2.06×**, byte-identical (incl. dfp/ffp illumination-correction path). Speedup here is entirely channel-parallel assembly/pyramid (registration is serial-fallback at 6 tiles). Together with CRC (609 tiles/2 ch → 2.30×, registration-driven), this shows both the tile and channel axes scale. See `docs/benchmarks/exemplar-highchannel.md`.

### Two regressions the equivalence harness caught (validation working as intended)
- Thread oversubscription flipped a borderline spanning-tree edge (→700 px) via FFT low-bit drift.
- A refactor dropped EdgeAligner's `error > max_error → inf` invalidation; 336 bad edges survived and re-rooted components (700+ px). Shifts/errors were byte-identical: only the threshold step was missing. Pixel/shift diff caught it; code review had not.

### Not yet (remaining plan items)
- Change B (rFFT cross-correlation, algorithmic ~50%) not started.
- Change C (GPU phase correlation, cuCIM) not started (no GPU available here).
- Change D memory goal: assembly/pyramid are parallelized but still allocate full dense arrays; the WSI memory ceiling (upstream #242) is NOT yet fixed (needs chunked/streamed assembly).
- `compute_threshold` sampling and base-level deflate compression still serial.
- Stewardship: no tagged release; upstream contributions (issue #191, the data-defect report) not yet filed.

### Added
- `ACCELERATION-PLAN.md`: full rewrites.bio + Lazarus acceleration plan for ASHLAR.
- rewrites.bio Phase 1 artifacts: `README.md` (credits + AI disclosure), `CITATION.cff`, `docs/validation-policy.md` (equivalence spec), `CONTRIBUTING.md`.
- Equivalence-harness skeleton under `tests/equivalence/`.

### Phase 0: DONE (run 2026-07-17, PASS certificate in reference/REPRODUCE.md)
- Built the pinned `ashlar-reference:1.20.0` container (fixed: pyjnius needs full JDK, not JRE).
- Fetched exemplar-001 (3 cycles, 12 channels) via mcmicro `exemplar.nf`.
- Generated the golden reference: 175 MB pyramidal OME-TIFF + `tests/data/golden/exemplar-001.shifts.json` (6 tiles, 5-edge spanning tree, 2 layer cycles).
- Verified determinism: shift JSON byte-identical across two runs.

### Phase 0 scaffolding
- `reference/Dockerfile`: pinned ASHLAR v1.20.0 reference container (Python 3.12 + JRE).
- `reference/run_reference.py`: extractor that drives ASHLAR's real CLI unchanged (monkeypatch-records `EdgeAligner`/`LayerAligner`) and dumps alignment shifts in the harness schema.
- `reference/lazarus.yaml`: Lazarus integration contract for the reference.
- `reference/REPRODUCE.md`: Lazarus-style PASS/OFF certificate (pending run).
- `scripts/fetch_exemplar.sh`: fetch exemplar-001.
- `Makefile`: `reference-image`, `exemplar`, `golden`, `equivalence` targets.
- `tests/equivalence/dump_shifts.py`: reference engine wired to the container; `ashlar-fast` engine still TODO (no rewrite yet).

[Unreleased]: https://github.com/mc2-center/ashlar-fast/commits/main
