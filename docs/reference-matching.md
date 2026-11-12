# Reference narration → real dynamic footage

The supplied reference audio is preserved. The new picture is retrieved dynamic video, not the reference picture, generated B-roll, or static slides. Replacements are explicitly illustrative, not the original benchmark outputs. Original spoken factual claims have not been independently reverified.

## Tested preview

`runs/reference-match/output/参考原音-动态素材重剪-预览.mp4`

- 60.000 seconds, 1920×1080, 25 fps; 15,934,699 bytes, within the 20 MB chat attachment limit.
- 30 shots from 5 videos, each at most 3 seconds; 0 timeline gaps and 0 reused source ranges.
- Full decode passed; 6 final timepoints visually reviewed. Audio waveform correlation to retained reference audio is 0.998993 over 59.799 seconds, after 8 kHz mono decoding. This verifies retention, not a listening assessment.
- Some footage has unconfirmed reuse permission or ShareAlike/GPL obligations. This is a local review preview, not a cleared publication asset. See `qa.json` and source manifests.

## Reusable stages

1. Burned-caption OCR candidates (not ASR):
   `python -m real_video_agent.reference_ocr REFERENCE.mp4 RUN/ocr --tessdata .models/tessdata`
2. Review OCR against actual reference frames. Save `{"captions": [{"start": 0, "end": 2, "text": "..."}]}` as `reviewed-captions.json`. OCR can misread model names, numbers and punctuation; never label its unreviewed result verbatim.
3. Derive topic queries and retrieve current Commons metadata:
   `python -m real_video_agent.footage_search RUN/reviewed-captions.json RUN/search.json --expand`
4. Bounded real video acquisition, motion-range scoring and contact sheets:
   `python -m real_video_agent.footage_acquire RUN/search.json ASSET_DIRECTORY`
   Optional `--known-assets docs/reference-game-media.json` reuses an exact-source, SHA-verified previously downloaded clip when available. It is explicitly recorded as cached, not a new download.
5. Review each downloaded video's contact sheet and actual source page. Confirm relevance, safe crop/range, attribution, and rights obligations. Metadata license labels alone are not clearance. Search can return irrelevant videos, and the code rejects title mismatches rather than pretending every hit is relevant.
6. `python -m real_video_agent.reference_montage RUN` uses the run's `project.json`, `reviewed-captions.json`, and reviewed `assets.json`, renders original-audio montage, and writes `shot-plan.json` and `qa.json`.

## Actual automation boundary

- Real: OCR extraction, live public API queries, downloads, technical validation, crude pixel-motion range scoring, keyword/context cut planning, subtitle burn-in, audio preservation, render and complete decode.
- Agent-reviewed: OCR corrections, final scene relevance and illustration labels, source rights/context, final visual quality.
- Not implemented or claimed: CLIP-level semantic understanding, reliable arbitrary-query coverage, full autonomous copyright clearance, automatic fact verification of retained reference audio, publication.
- The original 5-source preview used agent-curated source windows. The later 10-query / 50-candidate discovery run is separate; do not retroactively claim that preview used a fully autonomous selection pipeline.
- Motion scoring finds changing pixels, not the meaning of a shot. A moving screenshot/irrelevant scene can pass its motion threshold, so visual review remains mandatory.
- Errors and unfilled concepts remain explicit. There is no silent fallback to synthetic clips or a claim of success after a failed API call.

## Tests

`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 $FRAMEWORK_VENV/bin/python -m pytest -q tests`

The last complete reference regression run passed 98 tests plus 51 subtests. This includes 42 new reference tests. Four found bugs were fixed: skipped short intervals, API errors counted as empty success, duplicate source aliases, and stale OCR frames on rerun. Additional acquisition tests are under development and must be rerun after changes.
