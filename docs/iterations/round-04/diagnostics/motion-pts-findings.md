# Screenshot composition clock investigation

The independently reproduced failing film SHA-256 was `2e637eb5075339ebeb432943c6fb95980468883237173120dbb5205b2504952f`. At the cut between shot 009 and 010 (frame 919), both screenshot planes had the same SHA-256 and dimensions 804 × 444. Their group clock was 303 frames, with offsets 0 and 59. This report concerns that historical render, before the subsequent supersampling change.

The actual source was approximately 24 fps. Seeking to source times 0.8 and 12.6 seconds left the composed segment streams starting at 0.033008 seconds. The screenshot's zoom clock started at zero, so overlay synchronization advanced it before the first encoded video frame. Both original segments and the final film exhibited the phase discrepancy.

| Measurement | Original | Reset after source `fps=30` |
|---|---:|---:|
| Each segment stream start | 0.033008 s | 0 s |
| Lossless boundary pixel MAD | — | 0 |
| Lossless boundary strongest 5% MAD | — | 0 |
| Production-encoded segment boundary strongest 5% MAD | 18.616 | 13.355 |
| Existing calculated strongest-5% threshold | 12.654 | 54.128 |
| Segment boundary audit | fail | pass |

The original final-film strongest-5% MAD was 18.223 against the unchanged threshold of 12. Adding `setpts=PTS-STARTPTS` after the source frame-rate conversion made the lossless composite ROI exactly equal to intended continuous screenshot reference frames 57, 58, 59 and 60. The original decoded frames instead matched later reference plateaus. Some adjacent reference frames are identical, so encoded pixels alone do not uniquely identify every individual frame number.

The reset was also tested before frame-rate conversion and worked for these two source cuts. The common output boundary after `fps=30` is the more direct place to establish a uniform source clock before overlays. Neither supersampling nor the audit formula was changed during this probe. The differing calculated threshold reflects the existing neighbor-frame baseline, not a relaxed gate.

Reproduction script: `diagnostics/motion_pts_probe.py`. Detailed historical measurements are archived in this iteration's `research/motion-pts-probe-4x-report.json`. The script reads source inputs and writes experimental outputs to a separately supplied directory; it does not patch production code.

`tests/test_composite_timing.py` then verified real FFmpeg composites with 24, 30 and 30000/1001 fps sources and nonzero seeks. Two separately rendered segments have stream start zero and PNG evidence ROIs identical to one uninterrupted motion reference. Removing only the clock reset inside the test reproduces both the nonzero start time and incorrect pixels. Motion sampling comes from the current runtime filter, rather than a fixed 4× assumption.

These checks demonstrate pixel/clock consistency for this defect. They do not establish overall aesthetic quality or subjective listening approval. The parent workflow must still rerender and audit every final-film cut, including independent zoom-quantization issues.
