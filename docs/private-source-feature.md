# Narrated original-footage review cut

Use this private render for a researched single-topic edit when the owner requests
a video with demonstrations, source dialogue or evidence-led comparisons. Retain
the source selection and reading notes in the episode. Reserve formal approvals
for the existing workflow. Run with the preview dependencies plus FFmpeg with
libass and Noto Sans CJK SC installed.

`python -m real_video_agent.source_feature PROJECT` reads `PROJECT/feature.json`
and writes a new review directory on every invocation. The plan has scope
`private-source-feature`, a short display `brand` and an ordered `shots` array.
Each shot has a unique `key`, a `kind`, a `title`, a visible `credit` and the
original `evidence_url`. The available shot kinds are:

- `footage` and `still` use a local `media` path, original HTTPS `url` and
  `sha256`. Footage has an optional source offset `at` in seconds.
- `native` uses the same inputs as footage, plus a `duration` and optional
  `sound_label`. It plays source sound, with the narrator and captions absent.
- `chart` uses a short `kicker` and one to three `items`, each a two-element
  array of display value and label. Percentage values use a 0–100 scale.
  Optional `highlights` maps a zero-based row index to a [start, end] interval.
- Narrated shots include the exact `text`, a mono 48 kHz 16-bit PCM `voice`
  file, and an `alignment` JSON containing that text and the recorded Edge
  WordBoundary events. Optional `native_tail` leaves a source-sound window.
- A `comparison` on footage supplies a second original `media`, `sha256` and
  `url`, two `labels`, and the shot-relative second `from`. Both streams use
  the same source clock. Use it only for corresponding before/after samples.
- A video `callouts` array works in either this renderer or the established
  briefing-film renderer. Each annotation has shot-relative `start` and `end`,
  plus a short `title` and `detail`. It keeps the clip playing underneath.

`review.json` binds the output, plan and inputs by SHA-256, with the exact frame
ranges. Inspect the current output at each comparison and listen through the
final audio or report the available verification. A successful decode does not
establish subjective listening quality or repeatable generation across topics.

For an explicitly requested ElevenLabs clone, set `ELEVENLABS_API_KEY` and
`ELEVENLABS_VOICE_ID` in the runner environment and add `--elevenlabs` to
the render command. It checks the signed plan, uses the returned character
timestamps, and reuses verified recordings on later edits. Generated narration
uses Multilingual v2 at normal speed, stability 0.54, similarity 0.82, style 0.12 and speaker boost. API keys belong in the environment.

For an original test animation, use `local_demo` with its project-relative
`source`, source `sha256` and `description` plus the existing media hash and
an on-screen credit naming the production test. To add a continuous music
bed, set `music_bed` with project-relative `media`, `sha256` and `credit`.
Normalize source ambience to −31 dBFS RMS and keep its gain steady through narration gaps. The fixed-level bed has a broad 2.2 kHz cut and fades away for source sound.
