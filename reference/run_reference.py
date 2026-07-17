"""Golden-reference extractor for ASHLAR v1.20.0.

Runs ASHLAR's *real* CLI orchestration (`ashlar.scripts.ashlar.main`) unchanged,
so the mosaic is byte-for-byte what stock ASHLAR produces — then captures the
`EdgeAligner` / `LayerAligner` objects via recording subclasses and serializes
their alignment shifts to the schema the equivalence harness expects.

We do NOT reimplement the pipeline (that would risk drift from upstream). We
monkeypatch `reg.EdgeAligner` / `reg.LayerAligner` with subclasses that register
each instance after `.run()`, then invoke the untouched CLI.

Runs INSIDE the pinned reference container (needs ashlar + JVM). See
reference/README.md.

Attributes captured (verified against reg.py @ v1.20.0):
  EdgeAligner.positions      Nx2 (y, x) final tile positions   reg.py:95
  EdgeAligner.spanning_tree  networkx.Graph                    reg.py:662
  EdgeAligner._cache         {(t1, t2): (shift, error)}        reg.py:641
  LayerAligner.shifts        Nx2 per-tile inter-cycle shift    reg.py:677/895
  LayerAligner.positions     Nx2 final positions               reg.py:678/901
  LayerAligner.errors        N   per-tile error                reg.py:896
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

UPSTREAM_VERSION = "1.20.0"

_recorded: dict[str, list] = {"edge": [], "layer": []}


def _install_recorders():
    import ashlar.reg as reg

    _OrigEdge = reg.EdgeAligner
    _OrigLayer = reg.LayerAligner

    class _RecEdge(_OrigEdge):
        def run(self):  # noqa: D102
            super().run()
            _recorded["edge"].append(self)

    class _RecLayer(_OrigLayer):
        def run(self):  # noqa: D102
            super().run()
            _recorded["layer"].append(self)

    # process_single() looks these up as reg.EdgeAligner / reg.LayerAligner
    # at call time, so patching the module attributes is sufficient.
    reg.EdgeAligner = _RecEdge
    reg.LayerAligner = _RecLayer


def _serialize() -> dict:
    if not _recorded["edge"]:
        raise RuntimeError("no EdgeAligner was run — did ashlar orchestration change?")
    edge = _recorded["edge"][0]

    edge_positions = {str(i): [float(y), float(x)]
                      for i, (y, x) in enumerate(edge.positions)}

    import networkx as nx
    spanning_tree = {}
    for ci, comp in enumerate(nx.connected_components(edge.spanning_tree)):
        sub = edge.spanning_tree.subgraph(comp)
        spanning_tree[str(ci)] = sorted(sorted((int(u), int(v))) for u, v in sub.edges)

    edge_cache = {
        f"{int(t1)}-{int(t2)}": [[float(s) for s in shift], float(error)]
        for (t1, t2), (shift, error) in edge._cache.items()
    }

    layer_offsets = {}
    # cycle 0 is the EdgeAligner (reference); layers are cycles 1..n
    for cyc, layer in enumerate(_recorded["layer"], start=1):
        layer_offsets[str(cyc)] = {
            str(i): [float(y), float(x)] for i, (y, x) in enumerate(layer.shifts)
        }

    return {
        "engine": "ashlar",
        "upstream_version": UPSTREAM_VERSION,
        "edge_positions": edge_positions,
        "spanning_tree": spanning_tree,
        "edge_cache": edge_cache,
        "layer_offsets": layer_offsets,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("imgs", nargs="+", help="input tile images / file pattern (one per cycle)")
    p.add_argument("-o", "--output", required=True, type=Path)
    p.add_argument("-m", "--maximum-shift", type=float, default=30.0)
    p.add_argument("--dfp", nargs="*", default=None)
    p.add_argument("--ffp", nargs="*", default=None)
    p.add_argument("--extra", nargs=argparse.REMAINDER, default=[],
                   help="extra flags passed verbatim to ashlar")
    args = p.parse_args(argv)

    _install_recorders()

    from ashlar.scripts.ashlar import main as ashlar_main

    ashlar_argv = ["ashlar", *args.imgs, "-m", str(args.maximum_shift),
                   "-o", str(args.output), "--pyramid"]
    if args.dfp:
        ashlar_argv += ["--dfp", *args.dfp]
    if args.ffp:
        ashlar_argv += ["--ffp", *args.ffp]
    ashlar_argv += args.extra

    rc = ashlar_main(ashlar_argv)
    if rc not in (0, None):
        print(f"ashlar exited {rc}", file=sys.stderr)
        return int(rc)

    shifts = _serialize()
    shift_path = args.output.with_suffix("").with_suffix(".shifts.json")
    shift_path.write_text(json.dumps(shifts, indent=2, sort_keys=True))
    print(f"wrote {args.output} and {shift_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
