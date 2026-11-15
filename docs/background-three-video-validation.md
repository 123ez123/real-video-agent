# Background automation: three-video validation status

**2026-11-15 deployment handoff: 1/3 functional films accepted; NASA awaits owner acceptance and robot review submission is blocked. No 3/3 validation pass.** See [Mac handoff](mac-handoff-20261115.md) for exact continuation and private data locations.
The current scope is three functional film validations: lighting tutorial,
robot chapters and the NASA replacement topic. No new covers are generated in
this round. The existing platform-packaging workflow remains available; it is
not removed, and existing package artifacts are preserved. No production timer
or publishing is enabled. Technical recovery checks are not film acceptance.

## Current production work

| Project | Current evidence-backed state | Remaining gate |
|---|---|---|
| `resilient-news-01` — Nod news | Four model calls recorded. The project remains in supplement/acquire after material shortage and access/authentication restrictions. No script or film is complete. | Find sufficient eligible footage through permitted sources or keep the gap visible. Do not retry a blocked host automatically or lower source requirements. |
| `resilient-tutorial-01` — lighting tutorial | Current MP4 measured by ffprobe: **71.800000 seconds, 1920×1080, video and audio streams**. Full QA and encoded-audio verification pass; host review `015` passed and the film controller is complete. Existing owner audio approval remains bound. | The corrected video message was actually sent; the authenticated owner accepted the current film at **09:19:02 UTC** (`choice=0`). Row status is **`delivered`**, bound to SHA-256 `b5557034d0d6365a67b72bab0a6592cf25d55d1adcc5516ca35f31f13ef24245`. No publication occurred. |
| `resilient-chapters-01` — robot folding | Current 143.1667-second MP4 passed technical QA; approved narration was preserved. SHA `8489d33daa730f6f4209b9686858fe2df1ba8a6f40b363ac4bcc7850062d7b8f`. The earlier 180-second target was not met. | Review `017` was rejected by a Windows separator mismatch in chapter artifact binding. Generic Path and normalization fixes pass regression; failed journal remains preserved, pending audited recovery. No final owner-approved film exists; this is not a three-minute stability pass. |
| `resilient-space-01` — NASA replacement | Eight CLI attempts recorded. Approved script restored by exact SHA; narration approval preserved through verified D-volume relocation. Current 47.9667-second MP4 passed QA and host review, SHA `8f34cc31e184cc97051172a3598688cb0a8799657d0423d2de1de37840de88db`. | The actual film was sent through Feishu. Current row is `waiting_user / delivery_confirmation`; only the owner can accept it. No final video acceptance yet. |

The NASA topic replaces the blocked news topic for the three-film functional
exercise. The original news attempts remain part of the recorded cost and
failure evidence, not a fourth success. Reused research leads and local media
still require source, decode, probe and current hash verification.

## Technical checks kept separate from film acceptance

- The dedicated background fault-recovery exercise passed 4/4 checks.
- The live supervisor upgrade and public-tool broker independent-restart
  reports show successful recovery. Scheduled production and auto-publish are
  both disabled.
- These checks establish orchestration/recovery behavior only. They do not
  establish factual accuracy, audio quality, visual quality, or approval of a
  film.
- The final corrected full suite recorded **1289 passed, 15 skipped, and 83
  subtests passed in 216.34 seconds**. Fish and shot-bank asset-compatibility targeted
  suites recorded 37 and 134 passes respectively.
- Generic compatibility now normalizes both shot-bank asset mappings and
  inspection lists at consumers. Cross-chunk zero-duration segments are
  coalesced, with failure evidence retained. These fixes establish workflow
  behavior, not film quality.
- The non-frame-aligned quote uses its exact 6.64-second source passage inside
  a 200-frame output window. A missed `audio_audit` consumer initially compared
  output-window duration against source duration and rejected otherwise valid
  PCM. That consumer was corrected with a red-to-green regression; 51 relevant
  tests passed. Re-auditing the same B MP4 passed full PCM and final AAC checks,
  without another render or TTS call.
- Video-only production now has the same mandatory owner acceptance boundary:
  controller completion alone does not mark `delivered`. The gate binds the
  current accepted film/review/QA inputs, supports scoped owner feedback, and
  rechecks delivery hashes. The optional full-package gate remains unchanged.
  The bridge/feedback/rework/media targeted suite passed 91 tests after the
  video-message correction. These protocol tests remain distinct from the real
  B owner acceptance above.
- The initial release test invocation failed with 728 setup errors because the
  operator had not created the parent of the requested basetemp directory.
  This was test setup, not product regression; the corrected full run above
  passed without changing product behavior to accommodate the setup error.
- The real Feishu failure was API `230055`: MP4 uploaded through `--file` did
  not match the outgoing message type. Video-only delivery now uses `--video`
  with `--video-cover`, a deterministic first frame of the current film. Its
  source and preview hashes are bound and checked; it is not a GPT platform
  cover. Failed sends retain sanitized diagnostics without success receipts.
- A live queue snapshot shows `resilient-chapters-01` and the NASA replacement
  research job `resilient-space-01` active at the same time, after the official
  watcher hot-reloaded its two-worker setting. This demonstrates concurrent
  project execution, not concurrent film approval or completion.
- Real Feishu text-revision feedback is still awaiting an actual user response.
  A test callback or simulated decision is not a real revision approval.

## Review, usage, and scope boundaries

The current B and C narration have real owner listening approval. B also has a
current host visual review pass and real final owner video acceptance.
NASA's earlier owner listening decision is valid again after exact restoration
of its approved script bytes; its film was sent and awaits acceptance. No task may
replace a real final owner decision with a host review or technical QA.
No earlier approval carries over after bound content changes. Do not publish or
enable timers as part of this validation. Mac behavior remains untested.

Per-project `flow/usage.jsonl` records observable controller/CLI calls and
provider-reported token usage. Cached input tokens are a component of reported
input, not additional tokens to add again. Host-side orchestration and agent
context consumption are not exposed in these records; do not estimate or report
them as zero, and do not infer total monetary cost from the visible rows.

Validation evidence is under the external
`real-video-agent-automation-validation/background-20261115` report directory
and each project's own flow, worker-attempt, and usage records. The latest
full-suite log is
`release-final-corrected/pytest.log`.
Subsequent chapter-path and Mac raster-font changes passed 86 targeted tests;
Remotion type checking passed. These are Windows checks, not Mac execution.
The two-project live snapshot is in
`real-video-agent-probes/queue-and-broker-20261115/two-projects-live.json`.
Keep those records append-only; retain blocked attempts and pending human
decisions.

For the measured runtime breakdown and bounded close-out plan, see
[the run retrospective](background-run-retrospective-20261115.md). The remaining
goal is to finish these three functional films and their owner video acceptance;
new covers, aesthetic refinement and longer-duration stability are outside this
round's close-out scope.
