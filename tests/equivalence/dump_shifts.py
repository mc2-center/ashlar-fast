"""Run a stitch and dump both the OME-TIFF mosaic and the alignment shifts.

Produces the golden reference (--engine ashlar, pinned container) and the
candidate (--engine ashlar-fast). The shift JSON captures the registration
result *before* assembly so drift is caught at the source.

Skeleton: the two `_run_*` engine hooks are TODO — wire them once the
resurrected reference container and the rewrite engine exist.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


REFERENCE_IMAGE = "ashlar-reference:1.20.0"


def _run_ashlar_reference(imgs: list[str], out: Path, maximum_shift: float) -> dict:
    """Run the pinned ASHLAR v1.20.0 reference container and return its shift dict.

    Runs `reference/run_reference.py` inside the pinned container (built from
    reference/Dockerfile), which drives ASHLAR's real CLI and dumps the shift
    JSON alongside the OME-TIFF. We mount the working tree so inputs/outputs are
    shared, then read the JSON the container wrote.
    """
    import subprocess

    workdir = Path.cwd().resolve()
    rel_imgs = [str(Path(i).resolve().relative_to(workdir)) for i in imgs]
    rel_out = str(out.resolve().relative_to(workdir))

    cmd = [
        "docker", "run", "--rm",
        "-v", f"{workdir}:/data", "-w", "/data",
        REFERENCE_IMAGE,
        *rel_imgs, "-m", str(maximum_shift), "-o", rel_out,
    ]
    subprocess.run(cmd, check=True)

    shift_path = out.with_suffix("").with_suffix(".shifts.json")
    return json.loads(shift_path.read_text())


ACCEL_IMAGE = "ashlar-fast:dev"


def _run_ashlar_fast(imgs: list[str], out: Path, maximum_shift: float) -> dict:
    """Run this rewrite (accel container) and return its shift dict."""
    import subprocess

    workdir = Path.cwd().resolve()
    rel_imgs = [str(Path(i).resolve().relative_to(workdir)) for i in imgs]
    rel_out = str(out.resolve().relative_to(workdir))

    shift_path = out.with_suffix("").with_suffix(".shifts.json")
    rel_shifts = str(shift_path.resolve().relative_to(workdir))
    cmd = [
        "docker", "run", "--rm",
        "-v", f"{workdir}:/data", "-w", "/data",
        ACCEL_IMAGE,
        *rel_imgs, "-m", str(maximum_shift), "-o", rel_out,
        "--dump-shifts", rel_shifts,
    ]
    subprocess.run(cmd, check=True)
    return json.loads(shift_path.read_text())


_ENGINES = {
    "ashlar": _run_ashlar_reference,
    "ashlar-fast": _run_ashlar_fast,
}

# Shift-dict schema (JSON) — both engines must emit exactly this:
# {
#   "engine": "ashlar" | "ashlar-fast",
#   "upstream_version": "1.20.0",
#   "edge_positions": {"<tile_idx>": [y, x], ...},
#   "spanning_tree": {"<component_idx>": [[u, v], ...], ...},
#   "layer_offsets": {"<cycle>": {"<tile_idx>": [y, x], ...}, ...}
# }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("imgs", nargs="+", help="input tile images / file pattern")
    p.add_argument("--engine", required=True, choices=sorted(_ENGINES))
    p.add_argument("-o", "--output", required=True, type=Path)
    p.add_argument("-m", "--maximum-shift", type=float, default=30.0)
    args = p.parse_args(argv)

    shifts = _ENGINES[args.engine](args.imgs, args.output, args.maximum_shift)

    shift_path = args.output.with_suffix("").with_suffix(".shifts.json")
    shift_path.write_text(json.dumps(shifts, indent=2, sort_keys=True))
    print(f"wrote {args.output} and {shift_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
