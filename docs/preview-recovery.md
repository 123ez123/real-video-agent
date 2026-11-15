# Preview checkpoints, preflight, and scoped voice recovery

This first increment adds a local CLI view, not a new scheduler, web dashboard,
renderer, auto-publisher, or approval shortcut. Existing production gates remain
authoritative. An engineering preview can exist while the formal controller is
still waiting for research, actual listening, or visual acceptance.

## Before work / after interruption

```sh
python -m real_video_agent.preview_status preflight runs/EPISODE --text
python -m real_video_agent.preview_status status runs/EPISODE --text
# Only when the intended cut needs Remotion:
python -m real_video_agent.preview_status preflight runs/EPISODE --require-remotion
```

Omit `--text` for JSON. Checks cover FFmpeg/ffprobe, available Chinese font,
voice input validity, compiled text/pause/delivery and voice selection freshness,
and credential availability **only if uncached Fish clauses need synthesis**.
The optional Remotion check detects the known Node network-interface prerequisite
failure; passing it is not proof of browser rendering. No remote requests occur;
account access, free quotas, billing, available disk budget and subjective quality
are not verified. Credential values are never returned or persisted.

The voice plan uses the exact cache validator used by `minute_voice.prepare`:
configuration identity, encoded bytes SHA, and Fish timestamp metadata SHA.
A valid cache survives process restart. Same-position text or delivery changes
regenerate only affected clauses; pause/gap-only changes require reassembly, not
new voice requests. New/reordered clauses may invalidate later positional caches.
Corrupt or partial JSON is a miss; it does not delete the old audio. Escaping
symlinks are rejected. Changed audio always needs fresh listening review.

If `next_action` is `compile_current_brief`, use the existing editorial compile
and review flow first. This command deliberately does not rewrite the script,
approve a brief, invoke TTS, or repair files itself. It reports reusable counts,
not a fabricated percentage of overall film completion or an ETA.

## Register an already rendered preview

```sh
python -m real_video_agent.preview_status register runs/EPISODE \
  --artifact engineering-preview/preview.mp4 \
  --dependency research/shot-plan.md \
  --dependency engineering-preview/preview-mix.wav
```

Register **only an output actually produced from the current inputs**. Include
all additional render dependencies (graphics, fonts/configs, source audio,
external asset-record files copied inside the project) with repeatable
`--dependency`; this is not automatic provenance for arbitrary renderers.

Registration probes and fully decodes the MP4, checks inputs did not change
during registration, and atomically saves `flow/preview.json`. It binds the
output SHA, episode/brief/script/shot bank/evidence, narration/timing, downloaded
`acquisition/**/source.mp4`, and explicit dependencies. Missing fixed inputs are
bound too, so creating them later invalidates the preview. Files must stay inside
the project. It does not register the file for web access or publication.

Status distinguishes `not_registered`, `preview_ready_unreviewed`,
`preview_stale`, and `invalid_checkpoint`. An identical old video cannot be
rebound to changed inputs by registering it again. An invalid checkpoint should
be inspected and preserved, not silently discarded. Registration is not proof
that a new arbitrary MP4 semantically matches a script; visual review is still
required. No `audio_review`, user acceptance or formal controller state is written.

## Validation of this increment

Tests cover actual FFmpeg preview probe/decode and restart-safe registration,
script/output staleness, rejecting old-output rebinds, one-clause resynthesis,
zero new requests for gap-only edits, interrupted cache recovery, tampered audio
and timestamps, malformed nested JSON, escaping symlinks, missing credentials,
and non-secret progress labels. Fish calls in unit tests are mocked, not billed.

A separate live local check reused all 11 previously generated Starship Fish
clauses with network synthesis replaced by a failure sentinel. The 59.30-second
narration SHA stayed identical; the registered preview recovered as
`preview_ready_unreviewed`. This did not repeat online TTS or imply listening.

Final Linux regression for this increment: **1318 passed, 10 skipped,
83 subtests passed** (66.13 seconds). Skipped checks remain unverified.
Independent review found and fixed stale-output rebinding, malformed JSON,
symlink containment, untrusted label export and preflight-priority issues.
