"""Channel-parallel pyramid writer.

`tifffile` consumes tiles from a generator and writes the file sequentially, so
the write itself stays serial. The cost is `Mosaic.assemble_channel` (per-tile
paste of the whole mosaic), called once per output channel. Those channels are
independent, so we assemble several concurrently in a bounded look-ahead and feed
the writer in order.

Threads (not processes): assemble_channel is large-array numpy + tile I/O
(GIL-releasing), and each assembled channel is ~(H*W*2) bytes — with processes
that array would have to be pickled back to the parent. Threads share memory and
read tiles safely via TifffileReader's thread-local handles.

Byte-identical: the per-tile blend-paste WITHIN a channel is unchanged and in the
same order; only distinct channels run concurrently, and tiles are yielded to the
writer in the original channel order.
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import skimage.transform
import tifffile
import zarr

from ashlar import reg


class ParallelPyramidWriter(reg.PyramidWriter):
    def __init__(self, *args, n_jobs=-1, max_prefetch=2, **kwargs):
        super().__init__(*args, **kwargs)
        # How many channels to assemble ahead of the writer. Each holds a full
        # channel array in RAM, so this bounds memory (max_prefetch * H*W*dtype).
        self.max_prefetch = max(1, max_prefetch)

    def base_tiles(self):
        h, w = self.base_shape
        th, tw = self.tile_shapes[0]
        tasks = [(m, ch) for m in self.mosaics for ch in m.channels]

        def assemble(i):
            m, ch = tasks[i]
            return m.assemble_channel(ch)

        with ThreadPoolExecutor(max_workers=self.max_prefetch) as ex:
            futures = {i: ex.submit(assemble, i)
                       for i in range(min(self.max_prefetch, len(tasks)))}
            next_submit = len(futures)
            for i in range(len(tasks)):
                if self.verbose:
                    m, ch = tasks[i]
                    print(f"    assembling channel {ch} ({i + 1}/{len(tasks)})")
                img = futures.pop(i).result()
                if next_submit < len(tasks):
                    futures[next_submit] = ex.submit(assemble, next_submit)
                    next_submit += 1
                for y in range(0, h, th):
                    for x in range(0, w, tw):
                        # copy -> contiguous (avoids a slow ndarray.tofile path)
                        yield img[y:y + th, x:x + tw].copy()
                img = None

    def subres_tiles(self, level):
        """Channel-parallel pyramid downsampling.

        Byte-identical to reg.PyramidWriter.subres_tiles: identical per-tile
        `downscale_local_mean` on the same regions of level-1, yielded in the
        same channel/tile order. Channels computed concurrently (each worker
        opens its OWN read handle on the file — the base levels are already
        fully written by the time this runs).
        """
        assert level >= 1
        num_channels, h, w = self.level_full_shapes[level]
        tshape = self.tile_shapes[level] or (h, w)
        th = tshape[0] * self.scale
        tw = tshape[1] * self.scale
        path, scale = self.path, self.scale

        def channel_tiles(c):
            tiff = tifffile.TiffFile(path)
            try:
                zimg = zarr.open(
                    tiff.aszarr(series=0, level=level - 1, squeeze=False))
                out = []
                for y in range(0, zimg.shape[1], th):
                    for x in range(0, zimg.shape[2], tw):
                        a = zimg[c, y:y + th, x:x + tw, 0]
                        a = skimage.transform.downscale_local_mean(a, (scale, scale))
                        if np.issubdtype(zimg.dtype, np.integer):
                            a = np.around(a)
                        out.append(a.astype(zimg.dtype))
                return out
            finally:
                tiff.close()

        with ThreadPoolExecutor(max_workers=self.max_prefetch) as ex:
            futures = {c: ex.submit(channel_tiles, c)
                       for c in range(min(self.max_prefetch, num_channels))}
            next_submit = len(futures)
            for c in range(num_channels):
                if self.verbose:
                    sys.stdout.write(
                        f"\r        processing channel {c + 1}/{num_channels}")
                    sys.stdout.flush()
                tiles = futures.pop(c).result()
                if next_submit < num_channels:
                    futures[next_submit] = ex.submit(channel_tiles, next_submit)
                    next_submit += 1
                for a in tiles:
                    yield a
            if self.verbose:
                print()
