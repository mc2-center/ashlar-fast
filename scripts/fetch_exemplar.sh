#!/usr/bin/env bash
# Fetch exemplar-001 — the small 3-cycle dataset ASHLAR's own CI uses.
# This is the golden-reference input for the equivalence harness.
set -euo pipefail

DEST="${1:-tests/data/exemplar-001}"
mkdir -p "$DEST"

# Canonical fetch: mcmicro's exemplar downloader (recommended — pulls the exact
# raw tile set + illumination-correction profiles the pipeline expects).
#   nextflow run labsyspharm/mcmicro/exemplar.nf --name exemplar-001 --path "$DEST"
#
# If nextflow is unavailable, the tiles are mirrored under the mcmicro S3 bucket
# used by ASHLAR CI (mcmicro.s3.amazonaws.com). Confirm the current object keys
# against .github/workflows/ci.yml in labsyspharm/ashlar before relying on them —
# they are versioned and have changed across releases.

if command -v nextflow >/dev/null 2>&1; then
    echo "Fetching exemplar-001 via mcmicro exemplar.nf into $DEST ..."
    nextflow run labsyspharm/mcmicro/exemplar.nf --name exemplar-001 --path "$DEST"
else
    echo "nextflow not found." >&2
    echo "Install nextflow, or download exemplar-001 tiles from mcmicro.s3.amazonaws.com" >&2
    echo "(see keys in labsyspharm/ashlar .github/workflows/ci.yml) into $DEST" >&2
    exit 1
fi

echo "exemplar-001 ready in $DEST"
