"""Parallel make_thumbnail.

Byte-identical to ashlar.thumbnail.make_thumbnail: only the per-tile read+rescale
(the expensive part) is parallelized; the blend-paste stays serial and in the
same tile order, so the overlapping-region blend result is unchanged.
"""
from __future__ import annotations

import numpy as np
from joblib import Parallel, delayed
from skimage.transform import rescale

from ashlar import utils

from .reader import TifffileReader

_TWORKER: dict = {}


def _read_rescale(path, channel, scale, i):
    r = _TWORKER.get(path)
    if r is None:
        r = TifffileReader(path)
        _TWORKER[path] = r
    return rescale(r.read(series=i, c=channel), scale)


def parallel_make_thumbnail(reader, path, channel, scale, n_jobs, backend):
    # Geometry identical to ashlar.thumbnail.make_thumbnail.
    positions = reader.metadata.positions - reader.metadata.origin
    full_shape = (positions + reader.metadata.size).max(axis=0)
    mshape = np.ceil(full_shape * scale).astype(int)
    mosaic = np.zeros(mshape, dtype=np.uint16)
    n = reader.metadata.num_images

    imgs = Parallel(n_jobs=n_jobs, backend=backend)(
        delayed(_read_rescale)(path, channel, scale, i) for i in range(n)
    )
    # Serial, in-order paste — preserves the exact blend of stock ashlar.
    for i, pos_s in enumerate(positions * scale):
        utils.paste(mosaic, imgs[i], pos_s, utils.pastefunc_blend)
    return mosaic
