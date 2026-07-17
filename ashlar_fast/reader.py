"""Picklable, JVM-free OME-TIFF reader compatible with ashlar.reg.Reader.

Reproduces ASHLAR's BioformatsMetadata tile geometry EXACTLY (verified against
the reference in tests): tile positions are

    [-PositionY, PositionX] / pixel_size          (µm -> px, y-axis flipped)

matching reg.py BioformatsMetadata.tile_position (the `position_microns *=
[-1, 1]` step) so downstream registration sees identical inputs.

Only OME-TIFF is handled here (the mcmicro/HTAN common case). Vendor formats
still route through BioFormats upstream — out of scope for this path, and we
fail loudly rather than guess.
"""
from __future__ import annotations

import threading
import xml.etree.ElementTree as ET

import numpy as np
import tifffile

from ashlar import reg

_OME_NS = "{http://www.openmicroscopy.org/Schemas/OME/2016-06}"


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


class TifffileMetadata(reg.Metadata):
    """Tile geometry parsed once from OME-XML. Holds no file handle → picklable."""

    def __init__(self, path: str):
        self.path = str(path)
        self._parse()

    def _parse(self) -> None:
        with tifffile.TiffFile(self.path) as tf:
            xml = tf.ome_metadata
            if not xml:
                raise ValueError(
                    f"{self.path}: no OME-XML metadata. TifffileReader handles "
                    "only OME-TIFF; use the BioFormats path for other formats."
                )
            self._dtype = np.dtype(tf.series[0].dtype)
        root = ET.fromstring(xml)

        images = [e for e in root if _strip_ns(e.tag) == "Image"]
        if not images:
            raise ValueError(f"{self.path}: OME-XML has no <Image> elements")

        positions_um = []
        sizes = []
        pixel_sizes = []
        channels = []
        for img in images:
            pixels = next(c for c in img if _strip_ns(c.tag) == "Pixels")
            a = pixels.attrib
            pixel_sizes.append(float(a["PhysicalSizeX"]))
            channels.append(int(a["SizeC"]))
            sizes.append((int(a["SizeY"]), int(a["SizeX"])))
            plane = next(
                (c for c in pixels if _strip_ns(c.tag) == "Plane"), None
            )
            if plane is None:
                raise ValueError(f"{self.path}: <Image> without <Plane> position")
            positions_um.append(
                (float(plane.attrib["PositionY"]), float(plane.attrib["PositionX"]))
            )

        if len(set(pixel_sizes)) != 1:
            raise ValueError(f"{self.path}: inconsistent PhysicalSizeX across tiles")
        if len(set(channels)) != 1:
            raise ValueError(f"{self.path}: inconsistent SizeC across tiles")

        self._pixel_size = pixel_sizes[0]
        self._num_channels = channels[0]
        self._sizes = np.array(sizes, dtype=int)
        # Flip Y to image coordinates, convert µm -> px. Matches reg.py:381-388.
        self._positions_px = np.array(positions_um, dtype=float) * [-1, 1] / self._pixel_size

    # --- ashlar.reg.Metadata interface ---
    @property
    def _num_images(self):
        return len(self._positions_px)

    @property
    def num_channels(self):
        return self._num_channels

    @property
    def pixel_size(self):
        return self._pixel_size

    @property
    def pixel_dtype(self):
        return self._dtype

    def tile_position(self, i):
        return self._positions_px[i]

    def tile_size(self, i):
        return self._sizes[i]


class TifffileReader(reg.Reader):
    """Reads one (tile, channel) plane on demand. Picklable (path + metadata)."""

    def __init__(self, path: str):
        self.path = str(path)
        self.metadata = TifffileMetadata(self.path)
        # Thread-local handle: tifffile is not safe for concurrent reads on one
        # TiffFile (shared file offset), so each thread gets its own. Also makes
        # the process-parallel case safe (fresh handle per worker process).
        self._local = threading.local()

    # keep the object picklable: drop the (thread-local, unpicklable) handles
    def __getstate__(self):
        state = self.__dict__.copy()
        state.pop("_local", None)
        return state

    def __setstate__(self, state):
        self.__dict__.update(state)
        self._local = threading.local()

    def _handle(self) -> tifffile.TiffFile:
        tf = getattr(self._local, "tf", None)
        if tf is None:
            tf = tifffile.TiffFile(self.path)
            self._local.tf = tf
        return tf

    def read(self, series, c):
        tf = self._handle()
        s = tf.series[series]
        # OME series axes are CYX; read just channel c's page (avoids loading
        # all channels).
        img = s.pages[c].asarray()
        if img.ndim != 2:
            raise ValueError(
                f"{self.path}: expected 2D plane for series {series} ch {c}, "
                f"got shape {img.shape}"
            )
        return img
