# Public tool broker

This optional trusted subprocess exposes finite public-data and local-frame tools to a
sandboxed background worker. It does not change the CLI sandbox, TLS validation,
global ACLs, logged-in browsers, controller state or human approvals.

Enable `public_tool_broker_enabled: true` in the private runtime configuration;
start with the repository Python:

```
python -m real_video_agent.public_tool_broker --home RUNTIME
```

`--once` executes one scan. The supervisor can own this as an independent child.
Only registered production rows in `queued` or `running` are scanned. A separate
OS lock and private receipt cover each request; the broker never takes the
episode lock held by production. Default per-project limit is 24 requests,
configurable to 1..100 with `public_capture_max_requests_per_project`.

The worker creates `flow/public-tool-requests/REQUEST-ID.json` atomically:

```json
{"action":"capture","url":"https://example.com","output":"flow/public-captures/REQUEST-ID"}
```

Only these three fields are accepted. IDs use the same safe ASCII syntax as
episode IDs; `output` must equal the displayed relative path. No headers,
credentials, shell commands, browser profiles or arbitrary destinations are
accepted. Links and junctions in tool paths are rejected.

For AIHOT discovery use `action: "fetch_aihot"`, with a URL under
`https://aihot.news/api/v1/agent/`, including optional query parameters. This is
GET only, with TLS verification, 30-second timeout, 2 MiB maximum, JSON/plain
text/Markdown responses only, and the same allowlist on every redirect. The
result is untrusted source material and requires original-source verification.

For inspecting a downloaded local video, use this separate exact schema:

```json
{"action":"inspect_media","media_path":"downloads/source.mp4","expected_sha256":"actual 64-character lowercase SHA-256","timestamps":[0.5,2.0],"output":"flow/public-captures/REQUEST-ID"}
```

Only existing project-local MP4/MOV/MKV/WebM/AVI containers are accepted; links,
junctions, external paths, wrong hashes and playlists are rejected. The trusted
runtime supplies absolute `local_media_tools.ffmpeg` and `.ffprobe` executables.
They receive fixed argument arrays, local-file-only protocol and container
allowlists, and no audio extraction, network or user-supplied command options.
Limits are 4 GiB input, 7,200 seconds, input dimensions up to 8,192 per side,
1..16 unique increasing timestamps inside the probed duration, 640×360 frames,
15 seconds per frame and 120 seconds total subprocess execution. Probe timeout
is 20 seconds. Input hashing occurs before/after inspection and on reuse.

Successful results have `inspected_pending_visual_review`, with labeled
`contact.png`, individual PNGs and `capture.json` all bound in the receipt.
Metadata records source hash, requested timestamps, measured duration/dimensions
and each frame hash. This is visual evidence awaiting inspection, not listening,
caption verification or source approval. Dependencies, execution access denial,
timeout, decode failure and invalid media have separate failure categories;
earlier files and partial frames are retained. A true local FFmpeg fixture
verified frame generation, reuse, unchanged source bytes/mtime and corrupt-file
rejection without any model call or real-runtime mutation.

Local timestamped transcription has a fourth fixed action, with no request-level
model or command parameters:

```json
{"action":"transcribe_media","media_path":"downloads/source.mp4","expected_sha256":"actual lowercase SHA-256","output":"flow/public-captures/REQUEST-ID"}
```

Configure private `source_transcription.model`, `.model_cache` (absolute path),
optional `.language`, and `.allow_model_download` (default false). The broker uses
the existing `source_transcript` CPU/int8 module, defaulting to cached `tiny.en`.
Only an explicit true private setting passes `--allow-model-download`; normal
requests force Hugging Face/Transformers offline mode and cannot opt into downloads.
The input must satisfy the local media hash/path/size rules, have an audio stream,
and measure at most 1,800 seconds. A contained subprocess has a 300-second overall
deadline including its 20-second probe allowance; timeout cleans its owned tree.

Successful `transcribed_pending_quote_review` receipts bind `transcript.json`,
`transcript.txt` and the tool metadata. Words/segments have machine timestamps;
`listening_reviewed`, `quotes_verified` and `audio_review_performed` remain false.
An automatic transcript never passes a quote, listening or editorial gate.

Poll `flow/public-tool-results/REQUEST-ID.json`. `started` is pending; successful
capture has `captured_pending_visual_review`; successful AIHOT retrieval has
`fetched_pending_source_review`. Neither is editorial approval. Read the
artifacts named in the receipt and check their hashes. A login wall or capture
failure is a failure, not usable evidence. The headless capture uses a fresh
anonymous browser and checks all intercepted resource URLs, not just documents.

Request hash and artifact hashes bind reuse. A changed request under an old ID
or changed artifact fails. An interrupted started attempt is not automatically
replayed: preserve it and use a fresh request ID after reviewing the failure.
Private receipts and `public-tool-broker-health.json` provide diagnostics. An
unreadable sandbox-created request remains a visible failure; the broker does
not change filesystem permissions to make it readable.

Validation on 2026-11-15: isolated broker actually retrieved example.com with
HTTP 200, a host-readable 1280x720 PNG and hashes. It also retrieved AIHOT's
public latest endpoint as Markdown with a source-bound response hash. This
proves broker tools outside the CLI sandbox; it does not prove sandbox request
handoff, final visual review, native background image generation or complete
unattended editorial production. No real runtime or Feishu account was changed
by these isolated probes.
