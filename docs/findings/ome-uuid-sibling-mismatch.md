# Finding: malformed OME-TIFF `TiffData` UUID/FileName refs silently swap cycles

**Severity:** high (silent wrong output) · **Status:** verified, reproducible ·
**Applies to:** RareCyte `.rcpnl`→OME-TIFF files like `COLNOR69MW2` (Synapse
syn25826362); likely a class of similarly-converted files.

## Summary

The `COLNOR69MW2` cycle files carry **off-by-one external references** in their
OME-XML `<TiffData>` elements: each file's `<UUID FileName="...">` points at the
*previous* cycle's filename, while the UUID value matches the file's *own* root
`UUID`.

| File | root UUID | `<TiffData><UUID FileName=...>` |
|------|-----------|--------------------------------|
| `COLNOR69MW2-cycle-1.ome.tif` | `56e48385…` | `FileName="…cycle-0.ome.tif"` UUID `56e48385…` |
| `COLNOR69MW2-cycle-2.ome.tif` | `a7dc76d7…` | `FileName="…cycle-1.ome.tif"` UUID `a7dc76d7…` |

## Consequence

Two OME-TIFF readers resolve this differently:

- **BioFormats** (used by stock ASHLAR/mcmicro) keys on the `FileName`. When the
  referenced sibling is **present in the same directory**, it reads that sibling's
  pixels instead of the file's own. So reading `cycle-2` returns `cycle-1`'s tiles.
- **tifffile** (used by `ashlar-fast`) keys on the UUID (which matches the file's
  own root) and reads the local IFDs → the file's actual pixels.

Because `cycle-1` references the non-existent `cycle-0`, BioFormats falls back to
local IFDs there and reads it correctly. The corruption only bites `cycle-2+`
when the prior cycle is co-located — which is the normal mcmicro layout.

## Verification (reproducible)

Fresh process, cycle-2 tile 0 mean intensity:

| Reader / condition | tile-0 mean |
|--------------------|-------------|
| BioFormats, sibling `cycle-1` present | **11932.0** (== cycle-1 tile 0) |
| BioFormats, sibling absent (isolated dir) | **7756.5** |
| tifffile (any condition) | **7756.5** |

Cross-cycle tile correlation (same slide, consecutive rounds → should be high):

| Pairing | corr(cycle1[0], cycle2[0]) |
|---------|----------------------------|
| tifffile / accel | **0.73** (correct — same tissue) |
| BioFormats + sibling present | 1.00 (identical bytes = wrong, it's cycle-1) |
| unrelated tiles (baseline) | 0.17 |

`array_equal(bioformats_cycle2_tile0, tifffile_cycle1_tile0) == True` confirms
BioFormats returns cycle-1 bytes for cycle-2.

Scripts: `benchmarks/` and the diagnostics under `tmp/` (`truth.py`,
`ome_uuid_check.py`, `iso_test.py`).

## Impact on this project's validation

Our first CRC golden (both cycles co-located) was **corrupted by this bug**:
stock ASHLAR aligned cycle-2 using cycle-1 pixels, giving layer offsets that
differed from `ashlar-fast` by up to 670 px. Regenerating the golden with each
cycle **isolated** (sibling absent → BioFormats reads correctly) made
`ashlar-fast` **byte-identical** to stock (0 px shift diff, 0 pixel diff across
all 7 pyramid levels).

**`ashlar-fast` produces the scientifically correct result here regardless of
directory layout**, because tifffile does not follow the bad `FileName` ref.

## Root cause & attribution (per rewrites.bio 4.4)

This is a **data/metadata defect** in the converted files (bad `FileName` in
`TiffData`), not a bug in ASHLAR's algorithm. BioFormats is arguably following
OME companion-file semantics; tifffile is more lenient. Before reporting
anything upstream:

- [x] Reproduced with the original tool (BioFormats) on clean input.
- [x] Ruled out our reimplementation (tifffile reads match BioFormats when the
      sibling is absent).
- [ ] File a **human-written** report to the data producer (RareCyte/HTAN
      contact) about the off-by-one `FileName`; optionally note the silent-swap
      hazard to mcmicro/ashlar docs. Do **not** auto-file; no AI-generated repro.

## Defensive check for ashlar-fast

`TifffileReader` should warn if a file's `<TiffData>` `FileName` points to a
different existing file than itself (mismatch between root UUID and referenced
FileName) — a cheap guard that would have surfaced this immediately. Tracked as
a TODO.
