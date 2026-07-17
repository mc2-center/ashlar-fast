import numpy as np
from ashlar import reg
from ashlar_fast.reader import TifffileReader

raw = "/data/tests/data/exemplar-001/exemplar-001/raw/exemplar-001-cycle-06.ome.tiff"
bf = reg.BioformatsReader(raw); bm = bf.metadata
tf = TifffileReader(raw); tm = tf.metadata

def ok(name, cond): print(f"  [{'OK' if cond else 'FAIL'}] {name}")

print("=== geometry ===")
ok("num_images", bm.num_images == tm.num_images)
ok("num_channels", bm.num_channels == tm.num_channels)
ok("pixel_size", np.isclose(bm.pixel_size, tm.pixel_size))
ok("pixel_dtype", bm.pixel_dtype == tm.pixel_dtype)
ok("size", np.array_equal(bm.size, tm.size))
ok("grid_dimensions", np.array_equal(bm.grid_dimensions, tm.grid_dimensions))
maxdiff = np.abs(bm.positions - tm.positions).max()
ok(f"positions (max abs diff {maxdiff:.2e} px)", maxdiff < 1e-6)

print("=== pixels ===")
a = bf.read(0,0); b = tf.read(0,0)
ok(f"tile0 ch0 shape {a.shape}=={b.shape}", a.shape==b.shape)
ok("tile0 ch0 identical", np.array_equal(a,b))
a = bf.read(5,3); b = tf.read(5,3)
ok("tile5 ch3 identical", np.array_equal(a,b))

print("=== picklable ===")
import pickle
r2 = pickle.loads(pickle.dumps(tf))
ok("reader round-trips through pickle", np.array_equal(r2.read(0,0), tf.read(0,0)))
