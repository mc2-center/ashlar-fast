"""ashlar-fast CLI.

Drop-in for `ashlar`'s OME-TIFF path: mirrors ASHLAR v1.20.0's command-line
interface flag-for-flag (same names, defaults, output/pyramid detection, and
illumination handling), reusing ASHLAR's Mosaic / TiffListWriter unchanged and
swapping in the parallel reader/aligners/writer. Unsupported paths fail loudly
rather than silently mis-behaving.

Supported == ASHLAR minus: --plates (HTS plate mode) and --barrel-correction,
which route through code paths this acceleration does not cover yet and are
rejected with a clear error. Non-OME-TIFF inputs are rejected by the reader.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

import networkx as nx
import numpy as np

from ashlar import reg

from .aligner import ParallelEdgeAligner, ParallelLayerAligner
from .reader import TifffileReader
from .writer import ParallelPyramidWriter

UPSTREAM_VERSION = "1.20.0"


def _fail(msg: str) -> int:
    print(f"ashlar-fast: error: {msg}", file=sys.stderr)
    return 1


# ---- shift dump (for the equivalence harness only; off by default) ----------

def _serialize(edge, layers) -> dict:
    edge_positions = {str(i): [float(y), float(x)]
                      for i, (y, x) in enumerate(edge.positions)}
    spanning_tree = {}
    for ci, comp in enumerate(nx.connected_components(edge.spanning_tree)):
        sub = edge.spanning_tree.subgraph(comp)
        spanning_tree[str(ci)] = sorted(sorted((int(u), int(v))) for u, v in sub.edges)
    edge_cache = {
        f"{int(t1)}-{int(t2)}": [[float(s) for s in shift], float(error)]
        for (t1, t2), (shift, error) in edge._cache.items()
    }
    layer_offsets = {
        str(cyc): {str(i): [float(y), float(x)] for i, (y, x) in enumerate(layer.shifts)}
        for cyc, layer in enumerate(layers, start=1)
    }
    return {
        "engine": "ashlar-fast", "upstream_version": UPSTREAM_VERSION,
        "edge_positions": edge_positions, "spanning_tree": spanning_tree,
        "edge_cache": edge_cache, "layer_offsets": layer_offsets,
    }


# ---- runtime helpers --------------------------------------------------------

def _process_axis_flip(reader, flip_x, flip_y):
    # Identical to ashlar.scripts.ashlar.process_axis_flip.
    metadata = reader.metadata
    _ = metadata.positions  # trigger lazy init
    metadata._positions *= [-1 if flip_y else 1, -1 if flip_x else 1]


def _detected_ram_bytes():
    for p in ("/sys/fs/cgroup/memory.max",
              "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            v = open(p).read().strip()
            if v not in ("max", ""):
                b = int(v)
                if 0 < b < (1 << 62):
                    return b
        except OSError:
            pass
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemTotal"):
                return int(line.split()[1]) * 1024
    except OSError:
        pass
    return None


def _auto_prefetch(n_jobs, num_channels, channel_bytes):
    cores = (os.cpu_count() or 1) if n_jobs in (-1, 0, None) else n_jobs
    cap = min(cores, num_channels)
    ram = _detected_ram_bytes()
    if ram and channel_bytes:
        cap = min(cap, max(1, int(0.5 * ram / channel_bytes)))
    return max(1, cap)


# ---- core pipeline (mirrors ashlar process_single) --------------------------

def process_single(filepaths, output_path_format, flip_x, flip_y, ffp_paths,
                   dfp_paths, aligner_args, mosaic_args, pyramid, quiet,
                   n_jobs, backend="loky", max_prefetch=None):
    mosaic_args = mosaic_args.copy()
    writer_args = {}
    if pyramid:
        writer_args["tile_size"] = mosaic_args.pop("tile_size", None)
    mosaics = []
    verbose = not quiet

    reader = TifffileReader(filepaths[0])
    _process_axis_flip(reader, flip_x, flip_y)
    ea_args = aligner_args.copy()
    # LayerAligner does not take alpha/max_error (matches ashlar); it uses
    # min_parallel_tiles rather than EdgeAligner's min_parallel_edges.
    la_args = aligner_args.copy()
    for a in ("alpha", "max_error"):
        la_args.pop(a, None)
    ea_min = la_args.pop("min_parallel_edges", None)
    if len(filepaths) == 1:
        ea_args["do_make_thumbnail"] = False
    edge = ParallelEdgeAligner(reader, n_jobs=n_jobs, backend=backend, **ea_args)
    edge.run()
    mshape = edge.mosaic_shape

    m0 = mosaic_args.copy()
    if ffp_paths:
        m0["ffp_path"] = ffp_paths[0]
    if dfp_paths:
        m0["dfp_path"] = dfp_paths[0]
    mosaics.append(reg.Mosaic(edge, mshape, **m0))

    layers = []
    for cycle, fp in enumerate(filepaths[1:], 1):
        lr = TifffileReader(fp)
        _process_axis_flip(lr, flip_x, flip_y)
        lkw = dict(la_args)
        if ea_min is not None:
            lkw["min_parallel_tiles"] = ea_min
        layer = ParallelLayerAligner(lr, edge, n_jobs=n_jobs, backend=backend, **lkw)
        layer.run()
        layers.append(layer)
        mc = mosaic_args.copy()
        if ffp_paths:
            mc["ffp_path"] = ffp_paths[cycle]
        if dfp_paths:
            mc["dfp_path"] = dfp_paths[cycle]
        mosaics.append(reg.Mosaic(layer, mshape, **mc))

    # Disable reader caching before assembly (matches ashlar reg.py:287).
    edge.reader = edge.reader.reader

    if pyramid:
        num_channels = sum(len(m.channels) for m in mosaics)
        channel_bytes = int(np.prod(mshape)) * np.dtype(edge.metadata.pixel_dtype).itemsize
        if n_jobs == 1:
            prefetch = 1
        elif max_prefetch and max_prefetch > 0:
            prefetch = max_prefetch
        else:
            prefetch = _auto_prefetch(n_jobs, num_channels, channel_bytes)
        if verbose:
            print(f"    channel assembly prefetch depth = {prefetch}")
        writer = ParallelPyramidWriter(mosaics, output_path_format,
                                       verbose=verbose, max_prefetch=prefetch,
                                       **writer_args)
    else:
        # Flat per-(cycle,channel) TIFF output: reuse stock ashlar writer
        # (serial; this acceleration targets the pyramidal OME-TIFF path).
        writer = reg.TiffListWriter(mosaics, output_path_format, verbose=verbose,
                                    **writer_args)
    writer.run()
    return _serialize(edge, layers)


# ---- CLI (mirrors ashlar.scripts.ashlar.main) -------------------------------

def build_parser():
    p = argparse.ArgumentParser(
        prog="ashlar-fast",
        description="Accelerated, drop-in stitch and align for multi-tile "
                    "cyclic microscope images (OME-TIFF path).")
    p.add_argument("filepaths", metavar="FILE", nargs="+",
                   help="Image file(s) to be processed, one per cycle")
    p.add_argument("-o", "--output", default="ashlar_output.ome.tif", metavar="PATH",
                   help="Output file. .ome.tif -> pyramidal OME-TIFF; a .tif with "
                        "{cycle}/{channel} placeholders -> per-channel TIFFs.")
    p.add_argument("-c", "--align-channel", type=int, default=0, metavar="CHANNEL",
                   help="Reference channel for alignment (0-based).")
    p.add_argument("--flip-x", action="store_true", help="Flip tile positions L-R")
    p.add_argument("--flip-y", action="store_true", help="Flip tile positions T-B")
    p.add_argument("--flip-mosaic-x", action="store_true", help="Flip output L-R")
    p.add_argument("--flip-mosaic-y", action="store_true", help="Flip output T-B")
    p.add_argument("--output-channels", nargs="+", type=int, metavar="CHANNEL",
                   help="Output only these channels (0-based). Default: all.")
    p.add_argument("-m", "--maximum-shift", type=float, default=15, metavar="SHIFT",
                   help="Maximum allowed per-tile corrective shift in microns")
    p.add_argument("--stitch-alpha", type=float, default=0.01, metavar="ALPHA",
                   help="Permutation-test significance level for alignment error.")
    p.add_argument("--maximum-error", type=float, default=None, help=argparse.SUPPRESS)
    p.add_argument("--filter-sigma", type=float, default=0, metavar="SIGMA",
                   help="Gaussian pre-filter s.d. in pixels (default: none)")
    p.add_argument("-f", "--filename-format",
                   default="cycle_{cycle}_channel_{channel}.tif", help=argparse.SUPPRESS)
    p.add_argument("--pyramid", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--tile-size", type=int, default=1024, metavar="PIXELS",
                   help="Pyramid tile size for OME-TIFF output")
    p.add_argument("--ffp", metavar="FILE", nargs="+",
                   help="Flat-field profile(s): one for all cycles or one per cycle.")
    p.add_argument("--dfp", metavar="FILE", nargs="+",
                   help="Dark-field profile(s): one for all cycles or one per cycle.")
    p.add_argument("--barrel-correction", type=float, default=0, help=argparse.SUPPRESS)
    p.add_argument("--plates", action="store_true", help="Enable plate mode for HTS data")
    p.add_argument("-q", "--quiet", action="store_true", help="Suppress progress display")
    # ashlar-fast additions
    p.add_argument("-j", "--n-jobs", type=int, default=-1,
                   help="Parallel workers (-1 = all cores)")
    p.add_argument("--backend", choices=("loky", "threading"), default="loky",
                   help=argparse.SUPPRESS)
    p.add_argument("--max-prefetch", type=int, default=None,
                   help="Channels to assemble concurrently (default: auto).")
    p.add_argument("--min-parallel-edges", type=int, default=None, help=argparse.SUPPRESS)
    p.add_argument("--dump-shifts", metavar="PATH", default=None,
                   help=argparse.SUPPRESS)  # for the equivalence harness
    p.add_argument("--version", action="version",
                   version=f"ashlar-fast (tracks ashlar {UPSTREAM_VERSION})")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)

    # --- fail loud on unsupported paths -------------------------------------
    if args.plates:
        return _fail("--plates (HTS plate mode) is not supported by ashlar-fast; "
                     "use stock ashlar for plate data.")
    if args.barrel_correction:
        return _fail("--barrel-correction is not supported by ashlar-fast; "
                     "use stock ashlar.")
    if args.backend not in ("loky", "threading"):
        return _fail(f"unknown backend {args.backend}")

    filepaths = args.filepaths

    # --- output/pyramid detection (identical to ashlar) ---------------------
    output_path = Path(args.output)
    op_tiff = bool(re.search(r"\.tiff?$", output_path.name, re.IGNORECASE))
    ff_default = args.filename_format == build_parser().get_default("filename_format")
    if op_tiff and ff_default:
        args.filename_format = output_path.name
        output_path = output_path.parent
    else:
        if op_tiff and not output_path.is_dir():
            return _fail("Filename may be given via -o or -f, but not both.")
        if not re.search(r"\.tiff?$", args.filename_format, re.IGNORECASE):
            return _fail(f"Filename format does not end in .tif: {args.filename_format}")
    if not (output_path == Path("") or output_path.is_dir()):
        return _fail(f"Output location does not exist or is not a directory: {output_path}")
    if re.search(r"\.ome\.tiff?$", args.filename_format, re.IGNORECASE):
        args.pyramid = True
    if args.tile_size != build_parser().get_default("tile_size") and not args.pyramid:
        return _fail("--tile-size can only be used with OME-TIFF output")

    # --- illumination profile expansion (identical to ashlar) ---------------
    def expand(paths, kind):
        if not paths:
            return paths
        if len(paths) not in (0, 1, len(filepaths)):
            _fail(f"Wrong number of {kind} profiles. Must be 1 or {len(filepaths)}.")
            raise SystemExit(1)
        return paths * len(filepaths) if len(paths) == 1 else paths

    ffp_paths = expand(args.ffp, "flat-field")
    dfp_paths = expand(args.dfp, "dark-field")

    aligner_args = {
        "channel": args.align_channel, "verbose": not args.quiet,
        "max_shift": args.maximum_shift, "alpha": args.stitch_alpha,
        "max_error": args.maximum_error, "filter_sigma": args.filter_sigma,
    }
    if args.min_parallel_edges is not None:
        aligner_args["min_parallel_edges"] = args.min_parallel_edges  # EdgeAligner only
    mosaic_args = {}
    if args.output_channels:
        mosaic_args["channels"] = args.output_channels
    if args.pyramid:
        mosaic_args["tile_size"] = args.tile_size
    if not args.quiet:
        mosaic_args["verbose"] = True
    mosaic_args["flip_mosaic_x"] = args.flip_mosaic_x
    mosaic_args["flip_mosaic_y"] = args.flip_mosaic_y

    # min_parallel_edges applies to EdgeAligner; strip for LayerAligner mapping
    ea_min = aligner_args.pop("min_parallel_edges", None)

    output_path_format = str(output_path / args.filename_format)
    shifts = _run(filepaths, output_path_format, args, aligner_args, mosaic_args,
                  ffp_paths, dfp_paths, ea_min)

    if args.dump_shifts:
        Path(args.dump_shifts).write_text(json.dumps(shifts, indent=2, sort_keys=True))
        if not args.quiet:
            print(f"wrote shift dump {args.dump_shifts}")
    return 0


def _run(filepaths, output_path_format, args, aligner_args, mosaic_args,
         ffp_paths, dfp_paths, ea_min):
    ea_args = dict(aligner_args)
    if ea_min is not None:
        ea_args["min_parallel_edges"] = ea_min
    return process_single(
        filepaths, output_path_format, args.flip_x, args.flip_y, ffp_paths,
        dfp_paths, ea_args, mosaic_args, args.pyramid, args.quiet, args.n_jobs,
        backend=args.backend, max_prefetch=args.max_prefetch,
    )


if __name__ == "__main__":
    raise SystemExit(main())
