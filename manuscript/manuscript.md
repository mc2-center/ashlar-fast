---
title: "ashlar-fast: a parallel, drop-in reimplementation of the ASHLAR stitching and registration hot path"
author: "ashlar-fast contributors"
bibliography: references.bib
link-citations: true
csl: https://www.zotero.org/styles/nature
geometry: margin=0.75in
---

**Status:** work in progress. This preprint reports the first five accelerated
stages of an in-progress rewrite, validated for output equivalence on two real
datasets. It is not yet a complete drop-in replacement (see Known differences).

## Abstract

Highly multiplexed whole-slide microscopy (CyCIF, CODEX, and related methods)
produces mosaics of thousands of image tiles across tens of imaging cycles and
channels, which downstream single-cell analysis pipelines such as nf-core/mcmicro
consume after stitching and registration. ASHLAR is the canonical stitching and
registration tool for this data and the required, pipeline-gating step in
mcmicro. Its own publication states that it does not perform parallel processing;
in practice it is a single-threaded CPU tool whose runtime scales linearly with
total pixels, making it the dominant bottleneck on whole-slide inputs.
ashlar-fast is a Python reimplementation of ASHLAR's hot path that reuses
ASHLAR's own algorithm classes unchanged and replaces only the components that
force serial execution: a JVM-free, picklable OME-TIFF reader, process-parallel
per-tile registration for both intra-cycle (EdgeAligner) and inter-cycle
(LayerAligner) stages, and channel-parallel mosaic assembly and pyramid
generation. Output is **byte-identical** to stock ASHLAR v1.20.0 (zero pixel
difference across all pyramid levels and channels, and identical alignment shifts
and spanning-tree topology) on both a 609-tile two-channel colorectal whole-slide
image and the six-tile twelve-channel exemplar-001 dataset, including the
illumination-correction path. End-to-end wall-clock speedup on a single 8-core
node was 2.30x on the whole-slide image (registration-dominated) and 2.06x on the
high-channel exemplar (assembly-dominated), with the per-stage registration
speedup reaching 10.6x. ashlar-fast is open source under the same MIT license as
ASHLAR.

## Introduction

Multiplexed tissue imaging methods image the same slide over many cycles, each
adding channels, and tile the specimen into a grid of overlapping fields of view.
Reconstructing an analyzable image requires stitching the tiles of each cycle
into a mosaic and registering the cycles to one another at sub-pixel accuracy.
The nf-core/mcmicro pipeline [@mcmicro] performs this as its second step, after
illumination correction and before segmentation and quantification; every
downstream step depends on the stitched, registered OME-TIFF, so this step gates
the whole run.

ASHLAR (Alignment by Simultaneous Harmonization of Layer/Adjacency Registration)
[@ashlar] is the reference implementation and the only stitching module currently
supported by mcmicro. It computes pairwise phase-correlation alignments between
neighboring tiles, builds a minimum-error spanning tree over the tile graph,
places tiles by accumulating shifts along that tree, registers later cycles to
the reference cycle, and assembles a pyramidal OME-TIFF. Years of production use
have accumulated important behaviours: escalating overlap-window search, a
permutation-sampled error threshold that rejects spurious alignments, and
outlier rejection in inter-cycle registration.

ASHLAR's limitation is throughput. The ASHLAR paper reports that it "does not
currently enable parallel processing" and that runtime scales linearly with the
number of pixels in the reference channel [@ashlar]. It is a single-threaded
Python tool that reads pixels through a Java Virtual Machine (BioFormats via
pyjnius), performs per-tile-pair phase correlation in a serial loop, and
assembles the mosaic and pyramid serially. On whole-slide inputs (up to roughly
10^3 tiles across tens of cycles), this makes ASHLAR the slowest step in
mcmicro. Adjacent mcmicro components have already been accelerated (the BaSiCPy
illumination-correction step moved to GPU backends [@basicpy]), and general-purpose
GPU image-processing stacks exist (cuCIM [@cucim]), but ASHLAR itself remains
serial.

ashlar-fast is a reimplementation of ASHLAR's hot path that preserves ASHLAR's
output exactly while removing the serial bottlenecks. Rather than reimplement the
registration mathematics (and risk divergence), it imports and reuses ASHLAR's
own EdgeAligner, LayerAligner, Mosaic, and writer classes, and replaces only the
I/O layer and the serial control flow around them. Below we describe the design,
the equivalence validation on two real datasets spanning the tile axis and the
channel axis, and the per-stage and end-to-end speedups. We also report two
regressions that our byte-level validation caught during development, and a
metadata defect in a public dataset that the validation surfaced.

## Methods

### Development approach

ashlar-fast was implemented in Python with assistance from an AI coding tool
(Anthropic's Claude Opus 4.8 via the Claude Code command-line interface). The
development cycle was: parallelize one stage, run the accelerated pipeline and
the pinned reference on the same real input, compare outputs field-by-field and
pixel-by-pixel, diagnose any discrepancy to root cause, apply a targeted fix, and
proceed to the next stage. The same datasets used for equivalence validation were
also the datasets against which the implementation was refined; we do not
separate them.

### Reference and equivalence policy

The reference is stock ASHLAR v1.20.0, pinned in a container and driven through
its unmodified command-line entry point (the golden mosaic is produced by
ASHLAR's real orchestration; only the aligner objects are captured, by recording
subclasses, to dump alignment shifts). Because phase correlation is
floating-point, the equivalence policy names tolerances: per-tile alignment
shifts within 0.1 px, identical spanning-tree topology, and assembled pixels
within one intensity level. In practice the measured result was exact:
zero-pixel difference and zero-shift difference. To make results deterministic
and comparable, numeric libraries were pinned to a single thread per worker in
both the reference and accelerated builds (see Results, Regressions caught).

### Datasets (Table 1)

Two datasets were chosen to stress the two independent scaling axes. The
colorectal whole-slide image (CRC; Synapse syn25826362) has 609 tiles in a 21x29
grid over two cycles at one channel each, and exercises the tile axis
(registration-dominated). The exemplar-001 dataset (the ASHLAR continuous-
integration dataset) has six tiles over three cycles at four channels each,
twelve output channels total, with per-cycle illumination-correction profiles,
and exercises the channel axis (assembly-dominated). exemplar-001 is small enough
that its registration falls below the parallel crossover and uses the serial
path, isolating the assembly and pyramid contributions.

### Compute

All timings were measured on a single macOS arm64 host (12 physical cores), with
containers limited to 8 CPUs, warm page cache, single-threaded numeric libraries,
back-to-back on the same machine. Per-stage registration timings were measured
within a single warm process to remove JVM startup and cache effects.

## Implementation

**Overview.** ashlar-fast reuses ASHLAR's EdgeAligner, LayerAligner, Mosaic, and
PyramidWriter and overrides only four things: the reader, EdgeAligner
registration, LayerAligner registration, and the writer's assembly and pyramid
stages.

**Reader.** ASHLAR reads pixels through BioFormats over a JVM, and its reader is
not picklable, which is the specific reason process-based parallelism was never
added. ashlar-fast provides a picklable, JVM-free OME-TIFF reader
(`TifffileReader`) that reproduces BioFormats' tile geometry exactly, including
the y-axis flip and micron-to-pixel conversion. It uses thread-local file handles
so concurrent reads are safe. Vendor formats that require BioFormats are out of
scope for this path and fail loudly rather than silently.

**Registration.** EdgeAligner and LayerAligner both apply an independent phase
correlation per graph edge or per tile. ashlar-fast runs these across processes,
delegating each computation to ASHLAR's unmodified `register_pair` / `register`
methods so the mathematics is identical. To avoid pickling the full aligner per
task, each worker builds one lightweight aligner from cheap parameters (file path
and scalar settings) and reads tiles itself; the LayerAligner worker uses a shim
that binds ASHLAR's real `register`, `overlap`, and `intersection` methods. Below
a small edge/tile count the stock serial loop is used, so small inputs are never
slower than stock. The post-registration error-threshold invalidation and all
outlier-rejection logic are preserved verbatim.

**Assembly and pyramid.** ASHLAR assembles each output channel serially (per-tile
paste into the full mosaic) and generates pyramid levels serially. ashlar-fast
assembles distinct channels concurrently using threads with a bounded look-ahead
that feeds the serial TIFF writer in the original channel order; the per-channel
blend-paste is unchanged and in the same order, so output is byte-identical.
Threads (not processes) are used so the large channel arrays are not pickled
back to the parent. Pyramid downsampling is parallelized the same way, with each
worker opening its own read handle on the already-written base levels. The
concurrency depth is bounded by cores, channel count, and available RAM (each
concurrent channel holds a full mosaic array), detected at runtime.

## Results

### Validation

Output was compared to the stock ASHLAR v1.20.0 golden on both datasets across
four checks: per-tile alignment shifts, spanning-tree topology, per-pixel mosaic
values, and OME-TIFF pyramid structure. On both datasets all checks passed
exactly: alignment shifts differed by 0.0000 px, spanning-tree topology was
identical (including the 336 edges invalidated by the error threshold on the CRC
graph), and every pyramid level and channel was byte-identical (maximum absolute
pixel difference 0). The exemplar-001 comparison additionally exercises the
dark-field/flat-field illumination-correction path. The exact-zero result (rather
than merely within-tolerance) follows from reusing ASHLAR's own math and changing
only reader and control flow.

### Regressions caught by validation

Two defects introduced during development were caught by byte-level comparison
and would have been invisible to code review. First, thread oversubscription
(process workers each spawning multi-threaded FFT/BLAS) both slowed the run and
made per-edge error metrics vary in low bits, flipping a borderline spanning-tree
edge and shifting a component by roughly 700 px; pinning one thread per worker
fixed both. Second, a refactor accidentally removed EdgeAligner's
error-threshold invalidation step, so 336 over-threshold edges survived and
re-rooted whole components (700+ px displacement) while alignment shifts and
error values remained byte-identical. Only the pixel and shift comparison
surfaced it.

### A metadata defect surfaced during validation

Pursuing an equivalence failure on the CRC dataset revealed a defect in that
dataset's files rather than in either tool. Each cycle file's OME-XML `TiffData`
element carries an off-by-one external `FileName` reference (cycle N points at
cycle N-1's filename) while the embedded UUID matches the file's own root.
BioFormats follows the `FileName` and, when the referenced sibling file is
present in the directory (the normal mcmicro layout), reads the wrong cycle's
pixels; tifffile follows the UUID and reads correctly. Consequently stock ASHLAR
silently misregisters the second cycle on these files, while ashlar-fast is
unaffected. This is a data defect that BioFormats propagates and tifffile
happens to avoid; it is documented for a human-verified report to the data
producer, not automated.

### Performance (Tables 2 and 3)

On the CRC whole-slide image, EdgeAligner registration (1168 edges) dropped from
59.9 s to 5.65 s in a single warm process, a 10.6x stage speedup, with the shift
cache matching serial exactly. LayerAligner registration dropped similarly
(roughly 65 s to 6 s). End-to-end wall-clock, stock versus accelerated on the
same 8-core node, improved across the five accelerated stages from 323 s to
141 s (2.30x). On exemplar-001, where registration is trivial and the speedup
comes from channel-parallel assembly and pyramid, end-to-end improved from
13.82 s to 6.70 s (2.06x). Both remained byte-identical.

The end-to-end factor on the CRC image is bounded by Amdahl's law: after
parallelizing registration and thumbnails, the still-serial assembly, pyramid,
and compression dominate. The two datasets are complementary: the CRC gain is
registration-driven (tile axis) and the exemplar gain is assembly-driven
(channel axis). Real mcmicro inputs are large on both axes and across many
cycles (LayerAligner runs once per cycle), so the two effects compound beyond
what either single-axis benchmark shows here.

## Discussion

ASHLAR is the pipeline-gating step in mcmicro and, by its authors' own
statement, unparallelized. ashlar-fast removes the specific barriers to
parallelism (a JVM-bound, unpicklable reader and serial control flow) while
reusing ASHLAR's registration mathematics unchanged, and achieves byte-identical
output with a 10.6x registration-stage speedup and 2.06x to 2.30x end-to-end on
a single node across two datasets spanning the tile and channel axes.

The value of the rewrites.bio and Lazarus discipline was concrete here. Byte-
level equivalence against a pinned reference caught two regressions that produced
plausible-looking but wrong mosaics, and it surfaced a genuine metadata defect in
a public dataset. Reusing the original tool's own classes, rather than
reimplementing them, meant the accelerated output matched exactly rather than
approximately, and preserved production behaviours (window escalation, error-
threshold sampling, outlier rejection) without re-deriving them.

**Known differences and scope.** The command-line interface mirrors ASHLAR
flag-for-flag for the OME-TIFF path (same names, defaults, output/pyramid
detection, illumination handling, flips, and channel selection), and unsupported
paths fail loudly rather than mis-behaving: plate mode (`--plates`) and
barrel-distortion correction (`--barrel-correction`) are rejected with a clear
message, and non-OME-TIFF inputs are rejected by the reader (vendor formats still
require BioFormats). Flat per-channel TIFF output is supported through ASHLAR's
own serial writer; only the pyramidal OME-TIFF path is accelerated. Assembly of
single-channel data, base-level deflate compression, and the permutation-sampled
error threshold remain serial. A GPU phase-correlation path (cuCIM) is designed
but not yet implemented or validated. None of these affects the equivalence of
the validated paths.

**Sustainability.** Wall-clock reductions translate directly into node-hour and
energy reductions at cohort scale, where the per-cycle LayerAligner and per-
channel assembly costs multiply. We defer a quantified carbon estimate to a
future revision that measures on a fixed cloud instance.

ashlar-fast is a partial, output-preserving acceleration of ASHLAR's stitching
and registration hot path, designed as a drop-in replacement for the
OME-TIFF path, producing byte-identical mosaics while parallelizing the stages
that make ASHLAR the mcmicro bottleneck.

## Data and code availability

The ashlar-fast source, the pinned reference container, the equivalence harness,
and the benchmarking scripts used to produce every number in this paper are in
the project repository, together with a per-table source-data manifest in
`results/README.md`.

- CRC whole-slide image: Synapse syn25826362 (files syn25826363, syn25826364).
- exemplar-001: the ASHLAR continuous-integration dataset (mcmicro exemplar).
- Original tool: ASHLAR v1.20.0, https://github.com/labsyspharm/ashlar [@ashlar].

## Acknowledgements

We are grateful to Jeremy Muhlich, Yu-An Chen, Clarence Yapp, Douglas Russell,
and Peter Sorger for developing and maintaining ASHLAR, without which this
rewrite would not have been possible. This article was drafted with the
assistance of a large language model (Anthropic Claude Opus 4.8), with the
authors reviewing, editing, and verifying all content.

## References
