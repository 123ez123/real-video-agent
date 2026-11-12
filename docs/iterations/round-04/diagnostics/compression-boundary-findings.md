# Avoiding a second lossy generation of evidence text

After resetting source PTS and increasing screenshot supersampling, film SHA-256 `9465a47b2a1330c9016eea9a46d72115512e07c543ca104d6c0411cd76e6e6e2` still failed the unchanged screenshot-motion gate at frame 1117. The cut joins shot 013 and 014, displaying the same original screenshot.

The continuous uncompressed motion reference passed. Its strongest-5% boundary MAD was 10.854 against the existing calculated threshold 25.112. The old encoded intermediate segments increased this boundary difference to 18.020; the twice-encoded full film reached 18.790 against threshold 17.655 and correctly failed.

We changed only intermediate encoding from libx264 CRF 19 to CRF 0 for the two actual shots. Their decoded ROI frames then matched the continuous motion reference exactly: all four RGB-frame MAD values were zero. The production filters, source ranges, screenshot pixels, PTS reset, zoom sampling and gate formulas were unchanged.

| Frame 1117 experiment | Strongest-5% boundary MAD | Existing calculated threshold |
|---|---:|---:|
| Actual failing full film | 18.790 | 17.655 |
| Original CRF 19 intermediates, pair re-encode CRF 19 | 18.692 | 18.805 |
| Lossless intermediates, pair final CRF 19 | 9.873 | 18.608 |
| Lossless intermediates, pair final CRF 16 | 9.844 | 18.913 |

The other narrow-margin boundary at frame 1055 was checked independently. Lossless intermediates plus final CRF 19 produced 9.892 against threshold 27.675, compared with the original full film's 13.514 against 18.859. Final CRF 16 produced essentially the same boundary result, 9.884 against 27.707.

The decisive change was retaining lossless intermediate frames; lowering the final CRF had little effect on these measured boundaries. The two frame-1117 intermediate files grew from a combined 719,955 bytes to 10,729,228 bytes. This is a deliberate temporary-storage tradeoff, not a change in evidence or an extension/repetition of footage.

Reproduction: `diagnostics/compression_boundary_probe.py PROJECT OUT --cut 1117` (also tested with `--cut 1055`). Detailed reports are in the iteration's `research/motion-compression-cut1117.json` and `research/motion-compression-cut1055.json`.

The local pair experiments preserve original subtitle times but do not reproduce all earlier full-film encoder history. Their passing results therefore justify a candidate repair, not final approval. The complete film must be rendered again and all actual cuts checked with the original gate.

The real FFmpeg regression in `tests/test_composite_timing.py` now obtains encoder settings from the same `intermediate_video_options()` used in production. It compares decoded MP4 screenshot ROIs, as well as pre-encoder PNGs, with one uninterrupted motion reference at 24, 30 and 30000/1001 fps. This protects against silently reverting intermediates to a lossy setting.
