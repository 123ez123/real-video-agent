# Model-specific footage correction

The current requirement is actual demonstrations produced in the named model's test. Generic clock footage, Blender tutorials, Xonotic and unrelated racing footage are rejected even if they are thematically related or legally reusable.

## Identified original

Can It Code?, “Fable 5.2 is An Absolute Monster”, 2026-11-10:
https://www.youtube.com/watch?v=OpqQAXRr0t0

Official page metadata and description are saved in `runs/model-originals/verified_original_manifest.json` and `official_description.txt`. The original is 433 seconds. Its three tests are Clockwork in Blender, Neon Cube in Godot, and Formula in Godot. The author states Fable 5.2 at extra-high effort, with at most 3 helper agents. Costs: $36, $140 and $180. Previous clock cost $125, a 71.2% reduction.

Neon Cube uses external Tripo enemy models, CMU motion capture and Pixabay effects. Do not say every asset was generated from scratch by Fable. This is an attributed creator test, not our independently reproduced model run.

## Materialization and actual preview

No independent original media file was obtained. The official public player exposed SABR streaming; a direct request returned a Site Unavailable HTML response. No access restriction was bypassed. Source project packs point to Patreon and were not accessed or purchased. No explicit open reuse license was found.

The corrected preview is therefore extracted from the user-supplied reference, with the original source independently identified and the actual scene/UI matched. This distinction is displayed continuously in the video. It is not described as an independently downloaded result.

`runs/model-originals/output/Fable5.2-真实实测画面重剪.mp4`

60 seconds, 1080p, 30 cuts, three genuine model-test works, five source windows from one supplied reference video. No unrelated stock substitution. Source ranges: clock 90–98,100–118,118–132; shooter190–230; racing315–355, in the supplied reference. Cropped bottom270pixels to remove old captions, retained reference audio0–60, added aligned captions and source labels. File10,967,524bytes. Full decode passed and six final frames were visually reviewed.

SHA256: d3dcd9f1a3acfe37fbf2f072610819f0391f36a83a469a4b085e64abb03e0739

## New guard

`model_provenance.py` requires the exact model/version, work, creator, primary source, quote, reviewer, source and asset hashes, and reviewed on-screen identity. Search snippets and thematic tags do not qualify. `required_model` in the render config disables thematic fallback and validates prepared file hashes. This is an evidence gate, not an automated visual understanding model or an automatic license clearance.

The reusable strict renderer command is `python -m real_video_agent.reference_montage runs/model-originals`. The supplied reference file must still exist. Source extraction script used for this run is `/tmp/prepare_verified_model.py`; it is development scaffolding, not an independently downloadable original-source adapter.

All tests:192 passed,64 subtests passed. Current blocker remains independent original media retrieval. No publication is authorized or performed.

## Reusable identity verification (live tested)

`python -m real_video_agent.source_trace 'https://www.youtube.com/watch?v=OpqQAXRr0t0' --model 'Claude Fable 5.2' --creator 'Can It Code?' --works '{"Clockwork":["Clockwork"],"Neon Cube":["Neon Cube"],"Formula":["Formula"]}' --out runs/model-originals/automatic-source-trace.json`

This command was actually run against the official public page. It verified exact video ID, author, title model version and the three work names. It records page status, retrieval timestamp and response hash; it does not expose temporary signed media URLs. Original metadata availability does not count as on-screen identity review, rights clearance or a successful media download.
