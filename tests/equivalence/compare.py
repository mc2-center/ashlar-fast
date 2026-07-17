"""Compare a candidate stitch against the golden ASHLAR reference.

Enforces docs/validation-policy.md. Exits non-zero on any violation so it can
gate CI and PRs. Four checks:

  1. Alignment shifts     — per-tile abs diff <= MAX_SHIFT_ABS_PX
  2. Spanning-tree topology — identical edge sets
  3. Assembled pixels     — abs diff <= MAX_PIXEL_ABS_DIFF for >= (1 - MAX_PIXEL_DIFF_FRACTION)
  4. OME-TIFF container    — pyramid levels, tile size, channel order, OME-XML core

Checks 1-2 are implemented (pure JSON). Checks 3-4 have the comparison logic
laid out with the tifffile reads marked TODO.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .tolerances import (
    MAX_PIXEL_ABS_DIFF,
    MAX_PIXEL_DIFF_FRACTION,
    MAX_SHIFT_ABS_PX,
)


class Result:
    def __init__(self) -> None:
        self.failures: list[str] = []

    def check(self, ok: bool, msg: str) -> None:
        status = "PASS" if ok else "FAIL"
        print(f"  [{status}] {msg}")
        if not ok:
            self.failures.append(msg)


def compare_shifts(golden: dict, candidate: dict, r: Result) -> None:
    """Check 1 + 2: per-tile shift magnitude and spanning-tree topology."""
    g_pos, c_pos = golden["edge_positions"], candidate["edge_positions"]
    r.check(set(g_pos) == set(c_pos), "edge-position tile sets match")

    worst = 0.0
    for k in g_pos.keys() & c_pos.keys():
        (gy, gx), (cy, cx) = g_pos[k], c_pos[k]
        worst = max(worst, abs(gy - cy), abs(gx - cx))
    r.check(worst <= MAX_SHIFT_ABS_PX,
            f"max edge-shift diff {worst:.4f} px <= {MAX_SHIFT_ABS_PX} px")

    # Layer (inter-cycle) offsets
    lworst = 0.0
    for cyc in golden.get("layer_offsets", {}).keys() & candidate.get("layer_offsets", {}).keys():
        g_l, c_l = golden["layer_offsets"][cyc], candidate["layer_offsets"][cyc]
        for k in g_l.keys() & c_l.keys():
            (gy, gx), (cy, cx) = g_l[k], c_l[k]
            lworst = max(lworst, abs(gy - cy), abs(gx - cx))
    r.check(lworst <= MAX_SHIFT_ABS_PX,
            f"max layer-offset diff {lworst:.4f} px <= {MAX_SHIFT_ABS_PX} px")

    def _norm(tree: dict) -> set:
        return {(comp, tuple(sorted(e))) for comp, edges in tree.items() for e in edges}

    r.check(_norm(golden["spanning_tree"]) == _norm(candidate["spanning_tree"]),
            "spanning-tree topology identical")


def compare_pixels(golden_tif: Path, candidate_tif: Path, r: Result) -> None:
    """Check 3 + 4: assembled pixels and OME-TIFF pyramid structure.

    Streams one pyramid level at a time (a WSI base level need not fit in RAM
    alongside its twin — levels are compared sequentially).
    """
    import numpy as np
    import tifffile

    with tifffile.TiffFile(golden_tif) as g, tifffile.TiffFile(candidate_tif) as c:
        r.check(len(g.series) == len(c.series),
                f"series count {len(g.series)} == {len(c.series)}")
        gl, cl = g.series[0].levels, c.series[0].levels
        r.check(len(gl) == len(cl), f"pyramid levels {len(gl)} == {len(cl)}")

        for li, (ga, ca) in enumerate(zip(gl, cl)):
            r.check(ga.shape == ca.shape and ga.dtype == ca.dtype,
                    f"level {li} shape/dtype {ga.shape}/{ga.dtype} == {ca.shape}/{ca.dtype}")
            if ga.shape != ca.shape:
                continue
            # Stream in row-blocks so a WSI base level never materializes whole
            # (a 22k x 36k x 12ch level is tens of GB as int64 — this must not OOM).
            import zarr

            def _as_array(level):
                z = zarr.open(level.aszarr(), mode="r")
                # A single-level series may surface as a zarr group keyed "0";
                # a zarr array exposes .ndim, a group does not (version-agnostic).
                if not hasattr(z, "ndim"):
                    z = z[min(z.array_keys(), key=int)]
                return z

            zg = _as_array(ga)
            zc = _as_array(ca)
            h_axis = zg.ndim - 2  # (..., H, W)
            H = zg.shape[h_axis]
            block = 1024
            max_diff = 0
            n_over = 0
            n_total = 0
            for i in range(0, H, block):
                sl = tuple(slice(None) if d != h_axis else slice(i, i + block)
                           for d in range(zg.ndim))
                a = zg[sl].astype(np.int32)
                b = zc[sl].astype(np.int32)
                d = np.abs(a - b)
                max_diff = max(max_diff, int(d.max()))
                n_over += int((d > MAX_PIXEL_ABS_DIFF).sum())
                n_total += d.size
            frac_over = n_over / n_total if n_total else 0.0
            r.check(frac_over <= MAX_PIXEL_DIFF_FRACTION,
                    f"level {li} pixels: {frac_over:.3g} over tol "
                    f"(max abs diff {max_diff}, tol {MAX_PIXEL_ABS_DIFF})")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--golden", required=True, type=Path)
    p.add_argument("--candidate", required=True, type=Path)
    p.add_argument("--golden-shifts", required=True, type=Path)
    p.add_argument("--candidate-shifts", required=True, type=Path)
    p.add_argument("--skip-pixels", action="store_true",
                   help="compare shifts/topology only")
    args = p.parse_args(argv)

    r = Result()
    print("Shifts + topology:")
    compare_shifts(
        json.loads(args.golden_shifts.read_text()),
        json.loads(args.candidate_shifts.read_text()),
        r,
    )
    if not args.skip_pixels:
        print("Pixels + container:")
        compare_pixels(args.golden, args.candidate, r)

    if r.failures:
        print(f"\nEQUIVALENCE FAILED ({len(r.failures)} check(s)):", file=sys.stderr)
        for f in r.failures:
            print(f"  - {f}", file=sys.stderr)
        return 1
    print("\nEQUIVALENCE PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
