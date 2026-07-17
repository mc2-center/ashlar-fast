import time, os, numpy as np
from joblib import Parallel, delayed
from ashlar import reg, utils
from ashlar_fast.reader import TifffileReader

raw = "/data/tests/data/exemplar-001/exemplar-001/raw/exemplar-001-cycle-06.ome.tiff"
a = reg.EdgeAligner(TifffileReader(raw), channel=0, max_shift=30, do_make_thumbnail=False)
a.make_thumbnail(); a.check_overlaps(); a.compute_threshold()

# Grab one real overlap image pair (the exact work a per-edge alignment does).
its, i1, i2 = a.overlap(0, 1)
def work(_):
    # real Laplacian-whiten + Hann-window + FFT phase correlation, as in utils.register
    return utils.register(i1, i2, 0.0)

print("cpus:", os.cpu_count())
for N in (32, 128, 512):
    t=time.time(); [work(k) for k in range(N)]; ts=time.time()-t
    row=f"N={N:4d}  serial {ts*1000:7.0f}ms"
    for backend in ("threading","loky"):
        t=time.time(); Parallel(n_jobs=-1, backend=backend)(delayed(work)(k) for k in range(N)); tp=time.time()-t
        row+=f" | {backend[:4]} {tp*1000:7.0f}ms {ts/tp:4.1f}x"
    print(row)
