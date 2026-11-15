# Integration acceptance — 2026-11-15

## Verified

- Autoloop v1.8.5 installed in a dedicated private home; no OS startup service, no production timer.
- Three unattended short workflows against a real isolated hub, actual command workers and FFmpeg encode/full decode. Final run: 04:15:03–04:15:13 UTC. All three passed, no LLM calls. See `unattended-tests.json`.
- Normal run: a 2-second 640×360 test-pattern MP4, 198296 bytes, full decode passed. This is **not an editorial video**.
- Duplicate delivery and hub restart: same SHA-256 and unchanged modification time; fresh equivalent event did not render again.
- Missing input: no film before recovery; simulated owner answer resumes after input exists; repeated answer ignored. Simulation only in isolated test hub, never production listening approval.
- Genuine Feishu app/card: authenticated owner's button click recorded at 04:04:08 UTC; background task automatically resumed and completed at 04:04:09. No simulated owner call was used for this test. Identity/ref authentication is upstream; version binding is in the bridge.
- Full existing suite at the first integration milestone: **1025 passed, 14 skipped, 83 subtests passed**. After additional approval recovery/schema checks, focused integration/controller/editorial/post-delivery regression: **88 passed**. Final focused count is recorded separately if new checks are added.
- HTTP regression checks: actual server response, artifact range request, path traversal rejection, invalid Host and cross-site rejection, no owner credential in browser state.
- Real browser: 390px and 1280px layouts, filtering, keyboard focus, detail/artifact links, empty queue and disconnected hub. Technical media reached readyState 4 and began playback. Playback position retention was fixed after discovering polling recreated the media element; after polling the player retained ended=true, currentTime=2, duration=2 with no media error.

## Real background worker: useful failure, not a finished research/video claim

The initial model slug was unsupported by this CLI/account. The budget stopped repeated calls. The configured name was corrected using the host model cache to `gpt-5.6-luna`; the background worker then returned actual research artifacts with exit code 0. CLI reported **45967 tokens used** for the successful research turn; no monetary estimate is asserted. This is separate from the zero-model-call deterministic tests.

The worker reported AIHOT unavailable and missing independent creator test evidence. Its evidence JSON also did not match the next-stage schema (`Evidence lacks author`). We added downstream evidence validation to the research checkpoint and strengthened the generic worker contract. The task is now **needs_attention**, with the original controller's next research/repair request retained; no script, TTS or video was made. This failure must remain visible in the dashboard, not recolored as successful research.

The tests establish dispatch, restoration, decisions and observability. They **do not establish unattended high-quality keyword-to-film production**, actual model listening, or eight-minute stability. Background Notion also reported an authorization requirement; current desktop connector access is not inherited automatically.

## Fixes discovered during validation

1. HTTP handler method `headers` collided with BaseHTTPRequestHandler's incoming-header property. Reproduced failed HTTP response, renamed method, and covered with a live HTTP regression test.
2. Empty `channels: []` is invalid in Autoloop rules. Generated channel-free test rules now omit the field and run the upstream rule checker before launching.
3. A successful CLI exit/result file was insufficient to declare the research checkpoint passed. Existing downstream source/selection validation now decides eligibility.
4. Polling rebuilt a finished/paused media element. The board now retains unchanged details and pauses automatic refresh during playback.
5. Owner approval is committed before submit and reusable only for the same input binding after a restart; changed inputs require a new decision.

Screenshots contain only integration tasks and deliberately show the remaining research failure. Runtime databases, raw CLI logs, credentials, personal account IDs, media and auth links are not included.
