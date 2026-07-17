"""Single source of truth for equivalence tolerances.

Mirrors docs/validation-policy.md. Import these constants; never hardcode a
threshold in a test or comparator.
"""

# Per-tile alignment shift, in pixels. Matches ASHLAR's stated sub-pixel accuracy.
MAX_SHIFT_ABS_PX = 0.1

# Assembled mosaic: per-pixel absolute intensity difference allowed.
# 0 for lossless deflate paths; raise (with justification) only where FFT
# reordering provably changes rounding. Keep as tight as the data allows.
MAX_PIXEL_ABS_DIFF = 1

# Fraction of pixels permitted to hit MAX_PIXEL_ABS_DIFF (the rest must match
# exactly). Tighten toward 0 as the implementation matures.
MAX_PIXEL_DIFF_FRACTION = 0.0

# Spanning-tree topology and OME-TIFF container structure must match exactly —
# no tolerance knob. Enforced structurally in compare.py.
