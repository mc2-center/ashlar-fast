# Contributing to ashlar-fast

Thanks for considering a contribution. This project is a performance rewrite of
[`ASHLAR`](https://github.com/labsyspharm/ashlar) and follows the
[rewrites.bio](https://rewrites.bio/) framework. Please read this before opening a PR.

## The non-negotiable rule

**Output must match the original.** Every change must preserve the equivalence
target in [`docs/validation-policy.md`](./docs/validation-policy.md) — tile
shifts within 0.1 px, identical spanning-tree topology, matching OME-TIFF. A
speedup that changes the stitched result is a regression, not a feature. If a
change alters output it must either:

1. Be a bug fix where the original ASHLAR is also wrong (and we have filed it
   upstream), or
2. Be opt-in behind a flag defaulting to original-matching behavior.

PRs that change output without one of the above will be rejected.

## Guard against the two classic acceleration failures

Both are drawn from Lazarus's documented cases and apply directly here:

- **Silent CPU fallback** — a GPU path that quietly runs on CPU. Assert the
  device actually used; benchmark must confirm GPU utilization.
- **Silent numerical drift** — an FFT/GPU path that shifts pixels below the
  noise floor of casual inspection but fails the equivalence harness. Always run
  `tests/equivalence/` before claiming a speedup.

## How to propose a change

1. Open an issue first if non-trivial.
2. Bug fixes: include a failing equivalence test on a small public dataset
   (`exemplar-001` preferred).
3. New features: explain which real mcmicro usage needs it. We follow "build
   only what you need" (Principle 3.2) — unused features are maintenance debt.
   Unsupported ASHLAR flags must **fail loudly**, never silently no-op.
4. Run the equivalence suite and paste the comparison result in the PR.

## Reporting upstream bugs

If your work uncovers a bug in ASHLAR itself:

1. Reproduce it manually with the **original** tool on clean input.
2. Rule out this rewrite and rule out malformed input.
3. File it upstream **by hand** (candidate: issue
   [#191](https://github.com/labsyspharm/ashlar/issues/191)) with a minimal
   reproducible example.
4. Do **not** submit AI-generated reproductions or automated bug reports
   (Principle 4.4).

## AI assistance in contributions

Permitted. Disclose the tool + role in the PR description. The
output-equivalence requirement is identical for AI- and human-written code.
Never paste AI-generated text into upstream bug reports.

## Releasing

- Versioning: SemVer. Tag releases; update [`CHANGELOG.md`](./CHANGELOG.md).
- Re-validate against the latest upstream ASHLAR release per the validation policy.
