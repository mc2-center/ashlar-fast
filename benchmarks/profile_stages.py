"""Time each pipeline stage of a full ashlar-fast run to prioritize the next
acceleration. Patches the stage methods with accumulating timers, then runs the
real process(). Usage (in container):
    python /data/benchmarks/profile_stages.py <cyc1.ome.tif> <cyc2.ome.tif> <out.ome.tif>
"""
import sys
import time
from collections import defaultdict

from ashlar import reg
from ashlar_fast import run as accel_run

T = defaultdict(float)
N = defaultdict(int)


def timed(cls, name, label):
    orig = getattr(cls, name)

    def wrapper(self, *a, **k):
        t = time.time()
        try:
            return orig(self, *a, **k)
        finally:
            T[label] += time.time() - t
            N[label] += 1
    setattr(cls, name, wrapper)


for m in ("make_thumbnail", "check_overlaps", "compute_threshold",
          "register_all", "build_spanning_tree", "calculate_positions", "fit_model"):
    timed(reg.EdgeAligner, m, f"Edge.{m}")
for m in ("make_thumbnail", "coarse_align", "register_all", "calculate_positions"):
    timed(reg.LayerAligner, m, f"Layer.{m}")
timed(reg.Mosaic, "assemble_channel", "Mosaic.assemble_channel")
timed(reg.PyramidWriter, "run", "PyramidWriter.run(total)")

c1, c2, out = sys.argv[1], sys.argv[2], sys.argv[3]
t0 = time.time()
accel_run.main([c1, c2, "-m", "30", "-o", out])
total = time.time() - t0

print("\n=== stage breakdown ===")
for label in sorted(T, key=T.get, reverse=True):
    print(f"{label:28s} {T[label]:8.1f} s  ({100*T[label]/total:4.1f}%)  x{N[label]}")
pyr = T["PyramidWriter.run(total)"] - T["Mosaic.assemble_channel"]
print(f"{'  (pyramid gen, within writer)':28s} {pyr:8.1f} s  ({100*pyr/total:4.1f}%)")
print(f"{'TOTAL':28s} {total:8.1f} s")
