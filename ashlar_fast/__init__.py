"""ashlar-fast: accelerated, drop-in reimplementation of ASHLAR's hot path.

Strategy (rewrites.bio "Think Big" + "Work Small"): reuse ASHLAR's own
algorithm classes (EdgeAligner/LayerAligner/Mosaic/writers) unchanged so the
math is bit-identical, and swap only the two things that make it slow:

  1. reader.TifffileReader  — picklable, JVM-free OME-TIFF reader. Removes the
     per-read Python<->JVM marshalling AND unblocks process-based parallelism
     (ASHLAR's BioformatsReader is unpicklable, which is why it never parallelized).
  2. aligner.ParallelEdgeAligner — runs the embarrassingly-parallel per-edge
     phase correlations across processes instead of one Python for-loop.

Validated against the pinned ASHLAR v1.20.0 golden reference via
tests/equivalence/ (shifts within 0.1 px, identical spanning tree).
"""

from .reader import TifffileReader, TifffileMetadata
from .aligner import ParallelEdgeAligner, ParallelLayerAligner
from .writer import ParallelPyramidWriter

__all__ = [
    "TifffileReader", "TifffileMetadata",
    "ParallelEdgeAligner", "ParallelLayerAligner",
    "ParallelPyramidWriter",
]
