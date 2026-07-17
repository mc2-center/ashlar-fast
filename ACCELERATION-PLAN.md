# Accelerating ASHLAR — a rewrites.bio + Lazarus plan

**Target:** [`labsyspharm/ashlar`](https://github.com/labsyspharm/ashlar) v1.20.0 — the stitching/registration step of [nf-core/mcmicro](https://github.com/nf-core/mcmicro), and the pipeline's dominant single-threaded bottleneck.

**Two frameworks, two jobs:**
- **Lazarus** (doctordean.github.io/lazarus) → *Phase 0*: resurrect the original as a pinned, containerized, self-verifying **reference** and baseline. It makes the old thing run correctly; it does **not** make it fast.
- **rewrites.bio** (Seqera, 4 phases / 12 principles) → the governance + exact-emulation + benchmarking + stewardship discipline for the accelerated reimplementation.
- **The net-new engineering neither prescribes:** profiling the hotspots and doing the actual parallel/GPU performance work. That is the core of this plan.

---

## 1. Why ASHLAR is the bottleneck (evidence)

ASHLAR sits at pipeline step 2 (after BaSiC illumination correction, before segmentation/quantification) and is **required** — every downstream step waits on its OME-TIFF mosaic.

Root causes, confirmed in source (`ashlar/reg.py`, `ashlar/utils.py`):

1. **No parallelism.** `EdgeAligner.register_all()` is a plain Python `for` loop over graph edges. `assemble_channel()` and pyramid generation are serial per-tile loops. No `multiprocessing`/`dask`/`numba`/`cupy` anywhere. The ASHLAR paper (Muhlich 2022, PMC9525007) explicitly concedes: *"ASHLAR does not currently enable parallel processing."* Open issue [#191 "Parallelizing ashlar"](https://github.com/labsyspharm/ashlar/issues/191) is unresolved.
2. **Serial FFT phase correlation is the compute core.** `utils.register()` whitens (Laplacian), Hann-windows, calls `skimage.registration.phase_cross_correlation`, then **brute-forces all 4 FFT-periodicity quadrants** with `scipy.ndimage.shift` + full-array products — per pair, per escalating window size. Author's own TODO: *"Can we use real FFT for a ~50% overall speedup?"*
3. **JVM/BioFormats I/O overhead.** Every tile read crosses Python↔JVM via `pyjnius` and does a `byte_array.tostring()` copy. The reader is unpicklable (`__getstate__` drops `_reader`) — the key constraint that has blocked naive multiprocessing.
4. **Whole-tile, repeated reads + dense mosaic allocation.** Tiles read fully into RAM; the full-channel mosaic is one dense `np.zeros(shape)`. Source of the WSI memory ceiling (open issue [#242](https://github.com/labsyspharm/ashlar/issues/242)). Pyramid levels re-read the just-written TIFF from disk via zarr.

**Scaling:** runtime is *linear in total pixels* with no offsetting concurrency. Paper benchmark: 2 cycles of a 61 GB slide = 306 s single-threaded. Production HTAN/CyCIF/CODEX runs reach **20–60+ cycles at up to ~1 TB** (~10³ tiles) → many hours.

**What "fast" looks like elsewhere:** MIST (NIST) multicore CPU/GPU is **15–100×** faster; RAPID (GPU) is **6× stitching**; cuCIM/CuPy exposes a near-drop-in GPU `phase_cross_correlation`; palom (Sorger lab) already uses dask for out-of-core mosaics; BaSiCPy (the mcmicro step just upstream) already went GPU. Precedent is strong.

---

## 2. Phase 0 — Lazarus: resurrect + baseline (do this first)

Lazarus gives us a validated reference to measure against before we change a line of algorithm.

- [ ] `lazarus pin --date <last-commit-date> numpy scipy scikit-image pyjnius tifffile zarr` → reconstruct the commit-era dependency universe for v1.20.0.
- [ ] `lazarus resurrect https://github.com/labsyspharm/ashlar` → Scout reads repo + paper, writes a falsifiable sanity check, builds a pinned CPU container, emits the integration contract (`lazarus.yaml`: typed I/O, containerized entrypoint, smoke test).
- [ ] Run the resurrected reference on `exemplar-001` (the 3-cycle dataset the ASHLAR CI already uses) and record a `REPRODUCE.md` PASS certificate. **This is our golden output.**
- [ ] Adopt two Lazarus lessons as guardrails for the accelerated build:
  - *Catch accidental CPU-fallback* (the dMaSIF "forced everything to CPU" bug) — assert GPU is actually used.
  - *Catch silent numerical drift* (the Basset AUROC 0.675-vs-0.895 masking bug) — never let an accelerated path quietly change stitched pixels.

Output of Phase 0: a **pinned reference container + golden outputs + smoke test** that the rewrite must match. This directly feeds rewrites.bio Principles 1.2, 3.1, 3.3.

---

## 3. rewrites.bio Phase 1 — Philosophy (commit in writing before src/)

- **1.1 Credit.** README "How to cite" + `CITATION.cff` referencing Muhlich et al. 2022 (DOI 10.1093/bioinformatics/btac544), the exact upstream version tracked (v1.20.0), and the MIT license. Credit MIST/palom/cuCIM as prior art for the acceleration approach.
- **1.2 Emulate exactly — define equivalence now.** ASHLAR is floating-point, so **not** byte-for-byte. Proposed policy (name numbers before coding):
  - **Alignment shifts:** each tile position within **≤ 0.1 px** of stock ASHLAR (the paper's own sub-pixel accuracy claim) on `exemplar-001`; spanning-tree topology identical.
  - **Assembled pixels:** identical dtype/shape/axis order; per-pixel abs diff **≤ 1 intensity level** for deflate-lossless paths, or documented tolerance where FFT reordering changes rounding.
  - **Containers:** identical OME-TIFF pyramid structure, tile size, channel order, OME-XML metadata.
- **1.3 AI transparency.** Disclose AI tools used for codegen/refactor/tests; verification method ("against ASHLAR v1.20.0 on exemplar-001 + one WSI"); coverage gaps (e.g. "not yet validated on vendor CODEX tilesets / plate mode").

---

## 4. rewrites.bio Phase 2 — Planning (scope the re-architecture)

**2.1 Think big — is the tool boundary still right?** Two structural wins beyond a 1:1 port:
- Fold the **JVM out of the hot path**: read OME-TIFF tiles directly via `tifffile` (picklable, zero JVM), keep BioFormats only as a fallback for vendor formats. This unblocks multiprocessing *and* removes per-read marshalling.
- Share data **in-memory with the mcmicro DAG** where possible (BaSiC → ASHLAR) instead of round-tripping intermediates; at minimum stream tiles rather than re-reading.

**2.2 Work small — implementation cadence.** Smallest testable unit first, each validated against the golden output:
1. `utils.register()` on one tile pair → shift within 0.1 px of stock.
2. `EdgeAligner.register_all()` parallelized → identical shift dict.
3. Full `exemplar-001` mosaic → equivalence pass.
4. One real WSI (multi-cycle) → equivalence + speedup.

Reject "generate the whole tool then validate at the end."

---

## 5. rewrites.bio Phase 3 — Building (the actual acceleration)

Profile first (`exemplar-001` + one WSI) to confirm the split between I/O and compute, then attack in this order — cheapest-highest-ROI first:

| # | Change | Lever | Expected win | Risk |
|---|--------|-------|-------------|------|
| A | **Parallelize `register_all` across edges** (multiprocessing / joblib). Edges are independent, results dict-cached. Requires picklable reads → do the `tifffile` reader first. | CPU cores | ~N_core× on registration | Low (embarrassingly parallel) |
| B | **Direct rFFT cross-correlation** replacing the 4-quadrant `scipy.ndimage.shift` brute force in `utils.register`. | Algorithmic | author-estimated ~50% on the core | Med (must match sub-pixel shift) |
| C | **GPU phase correlation** via `cucim.skimage.registration.phase_cross_correlation` + CuPy FFTs (near 1:1 with the current skimage call). CPU fallback preserved. | GPU | MIST/RAPID show 6–100× | Med (numeric parity, dtype) |
| D | **Chunked / lazy mosaic assembly + streamed pyramid** (dask `map_overlap` or block writer) — fixes memory ceiling #242, avoids disk re-read for pyramid levels. | Memory + I/O | removes WSI OOM; some I/O | Med |
| E | **Read each tile once, drop `.tostring()` copies**, cache across alignment+assembly. | I/O | steady-state I/O | Low |

**3.2 Build only what's needed.** Audit which ASHLAR flags mcmicro actually uses (default `--maximum-shift 30`, `--dfp`/`--ffp` illumination). Support those first. Any unsupported flag must **fail loudly**, never silently drop.

**3.3 Pin & document.** Record upstream version, exact commands, datasets (exemplar-001 + WSI accession), the equivalence tolerances from §3, and an **upstream-update re-validation policy** (re-run equivalence within N weeks of each ASHLAR release — it's actively maintained by effectively one dev, jmuhlich, so track it).

**Testing gap to fill (critical):** ASHLAR has **no unit tests and no numerical fixtures** — CI is a single exit-0 smoke test. The rewrite must build the equivalence harness that doesn't exist upstream: compare (a) `EdgeAligner.positions`/`_cache` shift+error dicts and (b) output OME-TIFF pixels against the Phase-0 golden reference.

---

## 6. rewrites.bio Phase 4 — Stewardship

- **4.1 Governance before release:** `CONTRIBUTING.md`, `CHANGELOG.md`, versioned tags, issue triage, the re-validation policy.
- **4.2 Preserve compatibility (drop-in):** identical CLI flags, output filenames, OME-TIFF structure, channel order. Reversibility — swap the binary back in the mcmicro module and nothing downstream notices. Any divergence is a release blocker unless justified.
- **4.3 Open source:** MIT (matches upstream). SPDX headers.
- **4.4 Contribute upstream responsibly:** the CPU-fallback / rFFT / parallelization fixes are candidate PRs to ASHLAR itself (issue #191). Verify each manually against stock ASHLAR on clean input before filing; never auto-file AI repros. *(This is exactly Lazarus's "give back" pillar — the two frameworks converge here.)*

---

## 7. How the two frameworks divide the work

| Concern | Lazarus | rewrites.bio | This plan's net-new work |
|---|---|---|---|
| Get original running / pinned | ✅ commit-era pin, sandbox | — | — |
| Golden reference + smoke test | ✅ REPRODUCE.md certificate | ✅ 3.1 real-data validation | equivalence harness (none exists upstream) |
| Exact-emulation spec | integrity-of-verification | ✅ 1.2 named tolerances | the 0.1 px / pixel tolerances |
| **Profiling + parallel/GPU perf** | ❌ | ❌ | **A–E in §5 — the core** |
| Credit / AI disclosure / changelog | registry entry, agent-turns | ✅ 1.1 / 1.3 / 4.1 templates | fill templates |
| Drop-in compatibility | container contract | ✅ 4.2 CLI/format parity | keep mcmicro module swap-safe |
| Give back upstream | ✅ maintainer PRs | ✅ 4.4 | file #191 fixes, human-verified |

---

## 8. Recommended first moves

1. **Phase 0:** `lazarus resurrect` ASHLAR v1.20.0 → pinned container + golden `exemplar-001` outputs.
2. **Write the equivalence harness** (shift-dict + pixel comparison) — the missing upstream test infra.
3. **Profile** to confirm I/O-vs-compute split on `exemplar-001` + one real WSI.
4. **Land the `tifffile` picklable reader**, then **parallelize `register_all`** (change A) — biggest low-risk win, and the prerequisite for everything else.
5. Only then add **GPU phase correlation** (C) and **chunked assembly** (D).

Do not display the rewrites.bio badge until all 12 principles pass.
