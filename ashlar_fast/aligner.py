"""Process-parallel EdgeAligner.

ASHLAR's EdgeAligner.register_all is a serial Python loop over graph edges
(reg.py:629). Each edge's phase correlation is independent and the results are
stored in a dict keyed by tile pair — embarrassingly parallel. The only reason
upstream never parallelized it is that BioformatsReader is unpicklable; with
TifffileReader (picklable) the workers can each read tiles and register.

We subclass the stock EdgeAligner and override ONLY register_all, delegating the
actual per-pair math to the unchanged `register_pair`, so results are identical
to serial ASHLAR. The post-loop cache invalidation (max_error / max_shift) is
copied verbatim from reg.py:637-642.
"""
from __future__ import annotations

import numpy as np
from joblib import Parallel, delayed

from ashlar import reg
from ashlar import thumbnail as _thumbnail

from .reader import TifffileReader
from .thumbnail import parallel_make_thumbnail

# Per-process cache of a lightweight aligner. Pickling the full aligner (thumbnail,
# neighbor graph, cache) once *per task* dominated at high edge counts; instead
# each worker builds a minimal EdgeAligner ONCE from cheap params. register_pair
# only touches reader/metadata/max_shift_pixels/filter_sigma — not the thumbnail,
# graph, threshold, or cache — so this is equivalent to the full object.
_WORKER: dict = {}


def _worker_aligner(path, channel, max_shift, filter_sigma):
    key = (path, channel, max_shift, filter_sigma)
    a = _WORKER.get(key)
    if a is None:
        a = reg.EdgeAligner(
            TifffileReader(path), channel=channel, max_shift=max_shift,
            filter_sigma=filter_sigma, do_make_thumbnail=False, verbose=False,
        )
        _WORKER[key] = a
    return a


def _register_one(path, channel, max_shift, filter_sigma, key):
    """Worker: compute (shift, error) for one sorted tile-pair.

    key is sorted, so register_pair returns the canonical (un-negated) shift it
    would cache.
    """
    a = _worker_aligner(path, channel, max_shift, filter_sigma)
    shift, error = a.register_pair(key[0], key[1])
    return key, (shift, error)


def _reader_path(reader):
    """Unwrap CachingReader/BarrelCorrectionReader to the underlying file path."""
    while not hasattr(reader, "path") and hasattr(reader, "reader"):
        reader = reader.reader
    return reader.path


# Below this many edges, process-pool spawn (~250 ms) costs more than it saves,
# so we run the stock serial loop instead. Measured crossover on 8 cores is
# ~40 edges; 24 is a conservative default that guarantees we're never slower
# than upstream on small inputs.
MIN_PARALLEL_EDGES = 24


class ParallelEdgeAligner(reg.EdgeAligner):
    def __init__(self, *args, n_jobs=-1, backend="loky",
                 min_parallel_edges=MIN_PARALLEL_EDGES, **kwargs):
        super().__init__(*args, **kwargs)
        self.n_jobs = n_jobs
        # "loky" (processes) is the default: the per-edge cost is FFT phase
        # correlation on small arrays, which is largely GIL-bound, so threads
        # give ~1.3x but processes give near-linear speedup (~10x on 8 cores at
        # 512 edges). "threading" avoids pickling if a workload proves GIL-free.
        self.backend = backend
        self.min_parallel_edges = min_parallel_edges

    def make_thumbnail(self):
        if not self.do_make_thumbnail:
            return
        self.reader.thumbnail_scale = _thumbnail.calculate_scale(self.reader)
        if self.n_jobs == 1 or self.metadata.num_images < self.min_parallel_edges:
            self.reader.thumbnail = _thumbnail.make_thumbnail(
                self.reader, channel=self.channel, scale=self.reader.thumbnail_scale)
            return
        self.reader.thumbnail = parallel_make_thumbnail(
            self.reader, _reader_path(self.reader), self.channel,
            self.reader.thumbnail_scale, self.n_jobs, self.backend)

    def register_all(self):
        edges = [tuple(sorted((t1, t2))) for t1, t2 in self.neighbors_graph.edges]

        # Never-slower-than-stock guard: too few edges to amortize pool startup.
        if self.n_jobs == 1 or len(edges) < self.min_parallel_edges:
            if self.verbose:
                print(f"    {len(edges)} edges < {self.min_parallel_edges} "
                      "threshold — serial")
            return super().register_all()

        # Dispatch only cheap params (path + scalars), not the aligner object —
        # each worker builds its own lightweight aligner once and re-reads tiles.
        path = _reader_path(self.reader)
        results = Parallel(n_jobs=self.n_jobs, backend=self.backend)(
            delayed(_register_one)(
                path, self.channel, self.max_shift, self.filter_sigma, key
            )
            for key in edges
        )
        for key, val in results:
            self._cache[key] = val

        if self.verbose:
            print(f"    aligned {len(edges)} edges "
                  f"({self.backend}, {self.n_jobs} jobs)")

        # Post-loop cache invalidation — verbatim from reg.py
        # EdgeAligner.register_all (v1.20.0). Edges whose error exceeds the
        # sampled threshold or whose shift exceeds max_shift are set to inf so
        # build_spanning_tree drops them. (Omitting this silently keeps bad
        # edges and re-roots whole components — a 700+ px position error.)
        self.all_errors = np.array([x[1] for x in self._cache.values()])
        for k, v in self._cache.items():
            if v[1] > self.max_error or any(np.abs(v[0]) > self.max_shift_pixels):
                self._cache[k] = (v[0], np.inf)


# --- LayerAligner (inter-cycle) parallelization -----------------------------
# Runs once per cycle in mcmicro, so at real cycle counts (20-60) this dominates
# even more than EdgeAligner. LayerAligner.register(t) is independent per tile.

class _RefShim:
    """Stand-in for reference_aligner holding only what overlap() touches."""
    __slots__ = ("reader", "channel")


class _LayerShim:
    """Minimal object exposing exactly the attributes LayerAligner.register /
    overlap / intersection read, with the REAL ashlar methods bound so the math
    is identical (no reimplementation)."""
    __slots__ = ("reader", "channel", "filter_sigma", "reference_idx",
                 "reference_positions", "corrected_nominal_positions",
                 "reference_aligner")
    intersection = reg.LayerAligner.intersection
    overlap = reg.LayerAligner.overlap
    register = reg.LayerAligner.register
    metadata = reg.LayerAligner.metadata


_LWORKER: dict = {}


def _layer_shim(cyc_path, cyc_channel, ref_path, ref_channel, filter_sigma,
                ref_positions, corrected_nominal, reference_idx):
    key = (cyc_path, ref_path, cyc_channel, ref_channel)
    shim = _LWORKER.get(key)
    if shim is None:
        shim = _LayerShim()
        shim.reader = TifffileReader(cyc_path)
        shim.channel = cyc_channel
        shim.filter_sigma = filter_sigma
        ref = _RefShim()
        ref.reader = TifffileReader(ref_path)
        ref.channel = ref_channel
        shim.reference_aligner = ref
        shim.reference_positions = ref_positions
        shim.corrected_nominal_positions = corrected_nominal
        shim.reference_idx = reference_idx
        _LWORKER[key] = shim
    return shim


def _register_tile(cyc_path, cyc_channel, ref_path, ref_channel, filter_sigma,
                   ref_positions, corrected_nominal, reference_idx, t):
    shim = _layer_shim(cyc_path, cyc_channel, ref_path, ref_channel,
                       filter_sigma, ref_positions, corrected_nominal, reference_idx)
    shift, error = shim.register(t)
    return t, shift, error


class ParallelLayerAligner(reg.LayerAligner):
    def __init__(self, *args, n_jobs=-1, backend="loky",
                 min_parallel_tiles=MIN_PARALLEL_EDGES, **kwargs):
        super().__init__(*args, **kwargs)
        self.n_jobs = n_jobs
        self.backend = backend
        self.min_parallel_tiles = min_parallel_tiles

    def make_thumbnail(self):
        scale = self.reference_aligner.reader.thumbnail_scale
        if self.n_jobs == 1 or self.metadata.num_images < self.min_parallel_tiles:
            self.reader.thumbnail = _thumbnail.make_thumbnail(
                self.reader, channel=self.channel, scale=scale)
            return
        self.reader.thumbnail = parallel_make_thumbnail(
            self.reader, _reader_path(self.reader), self.channel,
            scale, self.n_jobs, self.backend)

    def register_all(self):
        n = self.metadata.num_images
        if self.n_jobs == 1 or n < self.min_parallel_tiles:
            return super().register_all()

        cyc_path = _reader_path(self.reader)
        ref_path = _reader_path(self.reference_aligner.reader)
        common = (cyc_path, self.channel, ref_path,
                  self.reference_aligner.channel, self.filter_sigma,
                  self.reference_positions, self.corrected_nominal_positions,
                  self.reference_idx)
        results = Parallel(n_jobs=self.n_jobs, backend=self.backend)(
            delayed(_register_tile)(*common, t) for t in range(n)
        )
        self.shifts = np.empty((n, 2))
        self.errors = np.empty(n)
        for t, shift, error in results:
            self.shifts[t] = shift
            self.errors[t] = error
        if self.verbose:
            print(f"    aligned {n} tiles ({self.backend}, {self.n_jobs} jobs)")
        # NB: LayerAligner has no cache-invalidation step (unlike EdgeAligner);
        # outlier rejection happens later in constrain_positions().
