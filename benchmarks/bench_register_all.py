"""Clean serial-vs-parallel timing of EdgeAligner.register_all on a real graph.

Same warm process for both, so OS page cache and JVM/import costs don't confound
the comparison. Times only register_all (the parallelized stage); reports total
edges. Run in-container: python /data/benchmarks/bench_register_all.py <ome.tif> [n_jobs]
"""
import sys
import time

import numpy as np

from ashlar import reg
from ashlar_fast.reader import TifffileReader
from ashlar_fast.aligner import ParallelEdgeAligner

path = sys.argv[1]
n_jobs = int(sys.argv[2]) if len(sys.argv) > 2 else -1


def prep(cls, **extra):
    a = cls(TifffileReader(path), channel=0, max_shift=30,
            do_make_thumbnail=False, verbose=False, **extra)
    a.make_thumbnail()
    a.check_overlaps()
    a.compute_threshold()
    return a


serial = prep(reg.EdgeAligner)
n_edges = serial.neighbors_graph.size()
t = time.time(); serial.register_all(); ts = time.time() - t

par = prep(ParallelEdgeAligner, n_jobs=n_jobs, min_parallel_edges=0)
t = time.time(); par.register_all(); tp = time.time() - t

# correctness: shifts must match (errors may differ in low bits across processes)
match = all(np.allclose(serial._cache[k][0], par._cache[k][0], atol=1e-6)
            for k in serial._cache)

print(f"tiles={serial.metadata.num_images}  edges={n_edges}")
print(f"register_all serial:   {ts:7.2f} s")
print(f"register_all parallel: {tp:7.2f} s  ({ts/tp:.2f}x, n_jobs={n_jobs})")
print(f"shift cache matches serial: {match}")
