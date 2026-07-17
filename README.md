# ashlar-fast

> ⚠️ **Working name — provisional.** A performance-accelerated, drop-in-compatible
> reimplementation of [ASHLAR](https://github.com/labsyspharm/ashlar), the
> stitching/registration step of [nf-core/mcmicro](https://github.com/nf-core/mcmicro).

Developed under the [rewrites.bio](https://rewrites.bio/) framework, with the
original resurrected and baselined via the [Lazarus](https://doctordean.github.io/lazarus/)
approach. See [`ACCELERATION-PLAN.md`](./ACCELERATION-PLAN.md) for the full plan.

## Why

ASHLAR is the dominant single-threaded bottleneck in mcmicro: it is required,
gates every downstream step, scales linearly with total pixels, and has **no
parallelism** (its own paper concedes this; upstream issue
[#191](https://github.com/labsyspharm/ashlar/issues/191)). Production whole-slide
runs (20–60 cycles, up to ~1 TB) take hours. This project keeps ASHLAR's
sub-pixel accuracy while parallelizing and GPU-accelerating the hot path.

## Status

🚧 Phase 0 — resurrecting the reference and building the equivalence harness.
Not yet usable. See [`CHANGELOG.md`](./CHANGELOG.md).

## Original tool

`ashlar-fast` is a rewrite of [`ASHLAR`](https://github.com/labsyspharm/ashlar)
by Jeremy L. Muhlich, Yu-An Chen, Clarence Yapp, Douglas Russell, and Peter K.
Sorger (Laboratory of Systems Pharmacology, Harvard Medical School). **All
algorithmic credit belongs to the original authors**; this project re-implements
their work to obtain performance improvements while producing equivalent output.

This rewrite tracks **ASHLAR v1.20.0** (2026-04-22).

Acceleration approach draws on prior art: [MIST](https://pages.nist.gov/MIST/)
(multicore/GPU stitching), [RAPID](https://pmc.ncbi.nlm.nih.gov/articles/PMC9539451/)
(GPU CODEX processor), [cuCIM](https://github.com/rapidsai/cucim) (GPU
scikit-image), and [palom](https://github.com/labsyspharm/palom) (dask out-of-core
mosaics).

## How to cite

If you use `ashlar-fast` in published work, please cite **both** the original
tool and this rewrite:

**Original (required):**
> Muhlich, J.L., Chen, Y.-A., Yapp, C., Russell, D. & Sorger, P.K. (2022).
> Stitching and registering highly multiplexed whole-slide images of tissues and
> tumors using ASHLAR. *Bioinformatics* 38(19):4613–4621.
> DOI: [10.1093/bioinformatics/btac544](https://doi.org/10.1093/bioinformatics/btac544)

**This rewrite (optional):**
> ashlar-fast contributors (2026). ashlar-fast: an accelerated reimplementation
> of ASHLAR. https://github.com/mc2-center/ashlar-fast

A machine-readable citation is provided in [`CITATION.cff`](./CITATION.cff).

## AI assistance disclosure

This rewrite was developed with assistance from AI coding tools, disclosed per
the [rewrites.bio](https://rewrites.bio/) framework.

### Tools used

| Tool | Role |
|------|------|
| Claude Code (Opus 4.8) | research, acceleration plan, repo scaffolding, equivalence-harness skeleton |
| _(add tools as used)_ | core algorithm implementation, test generation, docs |

### How AI output was validated

We do **not** rely on code review alone. Every equivalence claim is backed by
running the original tool and this rewrite on real data and comparing outputs:

- **Reference implementation:** ASHLAR v1.20.0, pinned in a container via the
  Lazarus resurrection flow (see [`docs/validation-policy.md`](./docs/validation-policy.md)).
- **Comparison method:** tile-position shifts within ≤ 0.1 px; assembled
  OME-TIFF compared per-pixel; spanning-tree topology identical. See the
  validation policy for exact tolerances.
- **Validation datasets:** `exemplar-001` (ASHLAR CI dataset) + one real
  whole-slide image; full hardware/accessions/commands under `docs/benchmarks/`.

### Known validation gaps

- No validation yet on vendor formats requiring BioFormats (CODEX, Zeiss `.czi`)
  — initial focus is the OME-TIFF / `filepattern` path.
- Plate mode not yet covered.
- GPU numerical parity vs CPU not yet characterized.

## License

MIT, matching upstream ASHLAR. See [`LICENSE`](./LICENSE).
