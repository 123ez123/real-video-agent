# Approved-audio briefing storyboard preview

This optional renderer creates a **private structure/graphics preview**, not a
finished source-footage film. It preserves the existing deep-dive and formal
film workflows. Do not use it to claim the production controller is complete.

First use `audio_workflow promote SOURCE VIDEO --user-acceptance "actual owner text"`.
The current approved narration, script and measured timestamp hashes must match.
Author `VIDEO/research/preview-plan.json` with scope `private-storyboard-preview`,
edition and one panel per beat (beat_index, section, title, at most three short
nodes, boundary and source). Then:

```sh
python -m real_video_agent.briefing_preview VIDEO
```

The renderer only uses original labeled editorial diagrams and the existing WAV.
It makes no external requests, never synthesizes or retimes speech, never writes
approval, publication, schedule or formal controller completion. Each run has a
new output directory; interrupted or failed runs cannot inherit a prior QA pass.
Source script/timing/WAV, approval, promotion, brief and panel plan are hashed
before reading and checked again after rendering. Existing review gates remain.

Subtitles group **raw same-synthesis Fish word times** for the unchanged naked WAV,
not the shifted film clock. Character mappings, nonempty words and temporal
ordering are checked. No ASR, character-proportional guessed timing or hearing
claim is made. User acceptance and host signal inspection are distinct.

For 2026-11-16 the 10-story/24-clause sample lasts 355.56 seconds. Full decoding
and frame inspection cover technical/layout checks only. The first visual pass
found a line crossing subtitles and a potentially misleading `人工验收` label;
these were removed/reworded as `仍需人工验收`, and product names were added to the
section labels. Final user video acceptance is pending. The original controller
remains at real-material research, not complete.

## Rights and evidence limitations

This sample uses no downloaded third-party visuals or music. Its diagrams do not
prove product availability or performance. It is intentionally not a six-minute
loop of unrelated footage. Three relevant official image candidates were also
found and inspected (Google Wallet, Kitesurf, AI Studio credits), but were not
used in this structure-only render. Their public reuse licenses are unverified;
Pine's promotional chart was excluded because its featured statistic was not
verified, and ElevenLabs returned 403 without any access bypass.

Further production needs real source screenshots/demonstrations, appropriate
rights review, claim-specific shot matching and a current-output final visual
review. A diagram storyboard does not satisfy those gates or the user's eventual
finished-video expectations. No timer or auto-publication is configured.
