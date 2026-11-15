# Background Autoloop integration

For executable macOS setup, separate test/production identities and the current handoff, see [Mac deployment](mac-deployment.md) and [2026-11-15 handoff](mac-handoff-20261115.md). Mac end-to-end execution is still unverified.

The background supervisor is deployed for explicitly registered jobs and dispatched work; each film still opts into its worker and budgets. The bridge does not replace `autopilot`, the audio gates, visual review or post-delivery checks. It does not install a production timer, publish videos, or enable paid services. The default dashboard is read-only and loopback-only.

## Local configuration

Program tested: agent-autoloop v1.8.5, Node 24.15.0, Windows. Official Feishu CLI: @larksuite/cli 1.0.100. Install the hub using its official installer with `--no-service` and a dedicated `AGENT_AUTOLOOP_HOME`, then unset that variable in other shells. The deployed home for this machine is `~/.real-video-autoloop`; integration runtime is `~/.real-video-agent`.

Use the project virtual environment. Windows Python lives under `.venv/Scripts/`; macOS under `.venv/bin/`. Do not copy virtual environments or `node_modules` across operating systems.

```text
python -X utf8 -m real_video_agent.automation init --hub-home /absolute/path/to/hub-home
python -X utf8 -m real_video_agent.automation configure-hub
python -X utf8 scripts/start_automation.py
```

`init` writes a local config and refuses to overwrite existing configuration. It does not install the upstream hub. `configure-hub` backs up the existing rules and adds only manual event rules. The supervisor starts the hub and board without an OS startup service; it refuses a second live hub. A local loopback port must be available. Dashboard: `http://127.0.0.1:3362/` by default. It is not accessible from a phone via that address.

Runtime settings are per-machine, outside Git:

- `projects_dir`: parent of registered new projects; episode IDs are portable, absolute paths are not copied from event text.
- `hub_home`: private Autoloop installation/config/SQLite directory.
- `codex_program`, `model`, `effort`, `worker_enabled`: actual locally supported CLI and model configuration. A desktop tool/model listing is not proof of CLI availability. `worker_enabled` starts false.
- `max_model_calls`, `model_timeout_seconds`: bounded dispatch attempts and per-call time. Failed attempts count; resuming does not reset the budget. This is not a monetary/token hard cap.
- `recovery_enabled`, `max_recovery_attempts`: bounded replay of durable outbox events and safe transient failures. Unknown external side effects are not retried automatically: inspect the partial outputs and attempt record, then use `background_worker review-retry` once after correcting/documenting the cause. This keeps the original model-call and Autopilot round budgets.
- `public_tool_broker_enabled`: optional finite broker for public-page capture and AIHOT lookups. Broker results remain untrusted evidence and require ordinary source/visual review. This is not a logged-in browser session.
- `feishu_media_enabled`: optional delivery of the current audio/video/package previews to the authenticated owner before decision cards. This is review delivery, never platform publishing.
- `feedback_enabled`: accepts authenticated owner free-text feedback at supported gates, stores an auditable version-bound plan, and queues scoped rework. It does not execute feedback as commands or approve the result.
- `usage_enabled` (per registration, via `--record-usage`): records observed model/public-tool usage in the project's `flow/usage.jsonl`. Token counts or billing remain unknown when the CLI does not expose them; this ledger is not a monetary cap.
- `dashboard_port`: local read-only board. `scheduled_production` must remain false in this integration.

Fresh `init` defaults to three model attempts and a disabled worker; existing projects can have different explicit budgets. Check the actual private configuration and account-supported CLI model on each machine rather than copying a historical model name. This small default is insufficient for a complete multi-job video. Raise a future project's budget only deliberately; do not repeatedly retry unavailable accounts/tools. The model's quality is still subject to existing evidence/editorial gates.

## Feishu

Use official `lark-cli config init --new` to configure a dedicated app. Obtain minimal user identity authorization (`contact:user.base:readonly`), enable robot capability and subscribe to `card.action.trigger` using the app's official setup flow. Then:

```text
python -X utf8 -m real_video_agent.automation configure-feishu
```

This reads the authenticated owner's open_id locally, creates a channel key without printing it, sets that owner as the answerer whitelist, and adds the Feishu channel to the video rules. Restart the hub after channel configuration changes. No credentials or identity records go into Git. Keep only one live callback listener per Feishu app: use a different app or no Feishu channel for Windows development after Mac takes over production.

Feishu cards route through the upstream authenticated callback/ref checks. The bridge additionally binds decisions to a job and current input hashes and commits the accepted decision before advancing. An old decision cannot approve changed audio. Audio acceptance means the user explicitly says they listened and accepts that exact track; it does not invent model listening. Free-text changes pause the task for review; they are never executed as shell commands.

When `feishu_media_enabled` is on, the bridge sends the current Opus preview before the listening card and the actual video, unique covers and copy before final delivery review. The owner must listen to the current audio and inspect the current video; stale hashes, failed sends and duplicate decisions cannot stand in for that review. Without media delivery enabled, use the local board on the production machine. Feishu is a decision channel, not a task dashboard.

## Background execution, broker and recovery

The background executor runs only registered jobs, one bounded attempt at a time, under the per-project lock. It preserves the existing Autopilot stage and evidence contracts. Research, draft, supplement and inspect jobs with a current `evidence_insufficient` or `material_shortage` report can create a specific supplement/research job automatically. This includes an inspect report finding only alternate encodings of the same video or no usable action footage. The original blocked request/report are preserved, the continuation stays at the appropriate research or supplement stage, and the existing `max_rounds` and model-call budget continue to apply. Dependency, authentication, quota and timeout/unknown-outcome failures do not become supplement jobs or success.

The Codex CLI worker has no native browser or logged-in user browser session. Public screenshots and AIHOT retrieval use the optional finite broker instead. Its cross-CLI request handoff was exercised successfully in `resilient-chapters-01`; this does not establish general native browser availability. Captured pages and returned text are untrusted input and still need source and visual checks. Native CLI image generation is unverified; a generated PNG was not readable across the process boundary. Platform GPT covers therefore still require the live host image-generation tool and host review. Do not describe the whole film/package flow as unattended.

The executor writes durable state and an outbox so a restart can replay dispatch without resubmitting an accepted job. Known-safe transient checkpoints may retry within the configured limit. If a worker ended with possible external side effects or an unknown outcome, inspect its attempt, broker receipts and partial artifacts; only then use `python -X utf8 -m real_video_agent.background_worker review-retry <project> --reason "..."` for one audited retry. The review is bound to the attempt and current pending job; it does not reset either budget. Audio listening approval and final video/package acceptance remain owner decisions. No timer or platform publisher is enabled.

The isolated supervisor integration report passed 4/4 orchestration checks; these are technical checks, not four completed films or editorial approvals. Usage tracking is opt-in and only reports values actually exposed by the CLI. The optional `background` dependency extra is `websockets>=15,<18` (`pip install -e ".[background]"`). Mac execution has not been validated.

## Manual usage

```text
python -X utf8 -m real_video_agent.automation register episode-001 --keywords "your topic"
python -X utf8 -m real_video_agent.automation emit episode-001
python -X utf8 -m real_video_agent.automation status
```

Use `--model-review` only for a model-release review requiring release-date validation. General topics do not automatically become model reviews. `--stop-after-job research` stops before downloading/TTS/rendering and only passes the checkpoint if the existing `episode.select` evidence contract passes. Missing source fields or coverage are not a successful handoff.

### Live host tools

When the current Agent session provides web inspection, screenshots, image generation and visual review, explicitly register a host worker. This is a live host workflow, not a claim that the background CLI has those tools or that human listening can run unattended:

```text
python -X utf8 -m real_video_agent.automation register episode-host-001 --keywords "your new topic" --worker-mode host --target-duration 60 --max-duration 90
python -X utf8 -m real_video_agent.automation emit episode-host-001
python -X utf8 -m real_video_agent.automation submit-host episode-host-001 --result /absolute/project/flow/current-result.json
```

The hub initializes the regular editorial controller with the duration constraints. Non-audio pending jobs appear as `awaiting_host_tools` and are described in `flow/host-request.json`, including the exact pending job hash. The host performs the actual job and writes the ordinary `autopilot.submit` result contract with real project-local artifacts. `submit-host` checks the current request and obtains the same per-episode OS lock as the bridge, submits through the original controller, then emits a persisted continuation event. It does not spend the background model-call budget. Default registrations remain `codex`; existing registrations without a mode keep that behavior.

Listening jobs still go through the authenticated, version-bound Feishu decision. `submit-host` cannot approve audio. Other reviews remain actual host duties with all existing controller checks. Prepared result files do not auto-approve themselves. Duplicate, stale and terminal submissions fail.

With `feishu_media_enabled: true` in private runtime configuration, the bot sends an Opus preview of the current narration before its listening card, without changing playback speed. After the reviewed platform package is submitted, it sends the actual video, unique cover images and platform copy before the delivery card. Input hashes are checked before sending; successful sends get local hash-bound receipts and stable CLI idempotency keys. Interrupted delivery resumes from those receipts. A send failure stops before asking the user to accept unavailable previews. The receiver is the already configured authorized owner; credentials and receiver identifiers are not copied to project deliverables. This option sends review material only and never publishes to video platforms.

If the controller accepted a result but event dispatch failed, run `automation dispatch-host episode-host-001`. This replays the stored event ID and never submits the result twice. A journal in `flow/host-submissions/` records preparation, acceptance or a failed controller submission. If a process dies during the controller submission itself, inspect the journal and current `flow/state.json` before recovery; do not erase records or blindly repeat side effects. New event delivery can resume an already-advanced controller without resubmitting the completed job.

### Explicit research findings with unresolved video gaps

The default research checkpoint remains strict: `episode.select` must pass. A task explicitly registered with `--stop-after-job research` may instead conclude that the investigation found useful evidence but insufficient material for a film. This is a different terminal status, `research_complete_with_gaps`, and never authorizes download, narration or rendering. Ordinary film tasks cannot use it.

Write a real conclusion inside the project, for example `research/research-conclusion.json`, with:

- `schema: "research-conclusion/v1"`, `video_ready: false`, a substantive `conclusion` and a nonempty list of specific `unresolved_gaps`.
- `source_ids` referencing the inspected `research/evidence.json`; that file still must pass the ordinary author, title, original-page-read, URL and provenance checks.
- `evidence_sha256` of that exact evidence file and `source_sha256` mapping the cited source IDs to `automation.fingerprint(source_row)`.

The ordinary current research result must include the evidence file and conclusion in its artifacts. Then explicitly close the scoped task:

```text
python -X utf8 -m real_video_agent.automation close-research episode-research --result /absolute/project/flow/current-result.json --report /absolute/project/research/research-conclusion.json
```

This submits the current research job but stops before controller advancement. It preserves failed attempts and spent budget, stores bound report/evidence hashes, and checks them again on duplicate delivery. It does not certify source truth automatically, turn missing videos into valid footage, or weaken normal film selection. The live host must inspect and substantiate the negative finding.

For explicitly paused/error tasks, fix the cause and run `automation resume <id>`. This preserves spent budget and files. Do not run the old direct CLI on the **same episode** while the bridge is active; bridge OS locks exclude other bridge writers, not arbitrary external programs. You can continue using the old entry points for separate episodes, or stop the bridge before taking over an episode manually.

### Inspecting a background executor interruption

An executor crash leaves an attempt as `starting`/`started`. `background_worker inspect`
reports `interrupted_unknown` when it cannot establish that the original process is
still running. This is not permission to retry. Do not delete the attempt or reset
its call budget. Inspect its partial result, stdout, screenshots and other outputs.

For new attempts with recorded CLI and executor PID creation identities, an
operator can explicitly acknowledge a verified interruption:

```text
python -X utf8 -m real_video_agent.background_worker inspect /absolute/project
python -X utf8 -m real_video_agent.background_worker acknowledge-interrupted /absolute/project --reason "Inspected the preserved outputs and external effects; explain why one new attempt is appropriate" --artifact project-relative/inspected-file
```

Repeat `--artifact` for additional inspected project files. Attempt-folder files
are inventoried automatically. This command verifies that the original processes
are dead, distinguishing PID reuse by creation identity. On Windows it requires
the recorded kill-on-close Job Object and dead executor owner; on POSIX the private
process group must be absent. Alive/unknown processes, missing identity records,
or uncertain containment reject acknowledgement. Older records lacking identities
need additional external investigation; a written reason does not prove process
death or absence of external effects.

The exact old attempt is preserved separately. Inspected file hashes, reason,
partial token usage and process evidence are recorded, then one hash-bound retry
review is created. Changed artifacts invalidate that review. This does not launch
the retry or approve audio: explicitly resume the registered automation task
afterward. Existing normal failed attempts continue to use `review-retry`.
CLI startup configuration errors are recorded as `configuration`, including the
real exit code when startup closes stdin; they are not automatically retried.
The executor preserves user configuration and does not inject unverified MCP
server overrides or use `--ignore-user-config`.

### Replacing a live supervisor without interrupting a model call

Use the hub's existing rule pause as a drain, rather than killing a running worker.
All calls below use the local `automation.hub(..., owner=True)` helper; owner keys
must never be printed. Record the initial rule state and maintenance responses in
private runtime storage. If the production rule was already paused, preserve that
pause and stop for operator inspection rather than automatically resuming it.

1. Read `GET /v1/state` and find the `lines` entry named `EZ 视频生产`. If it is
   unpaused, send `POST /v1/rules/EZ%20%E8%A7%86%E9%A2%91%E7%94%9F%E4%BA%A7/pause`
   with `{"reason":"Supervisor upgrade drain"}`. Save the exact returned
   `paused.since`. Do not pause other rules or set a timer. Existing queued runs
   wait; currently claimed work continues to its ordinary boundary.
2. Wait until the hub has no claimed production runs, no live automation work or
   Codex process remains, and broker requests in progress have finished. Queued,
   waiting-user and needs-attention states may remain. Inspect latest attempt
   outcomes; an unknown interruption is not a drained success. Preserve all
   callbacks and task records. Do not approve a decision to make draining finish.
3. Revalidate each PID's executable, command line, parent and creation time. Stop
   the **old supervisor interpreter first**, without a process-tree kill, so its
   legacy cleanup cannot react to a stopped dashboard by stopping the hub.
   Confirm its launcher exits. Then stop the known drained hub, dashboard
   interpreter/launcher and independent broker interpreter/launcher. Do not kill
   a broader terminal, Codex desktop or unrelated browser tree. Ensure the local
   hub and board ports are released and the broker lock is free.
4. Start `scripts/start_automation.py --home RUNTIME` using the repository Python
   in a hidden process, with persistent private stdout/stderr logs. On Windows use
   `Start-Process -WindowStyle Hidden`. Wait for fresh `supervisor-health.json`,
   live hub/board/broker child identities, a working hub API and dashboard, and
   `scheduled_production: false`. Verify the production rule is still paused.
   If startup fails, keep the pause in place and repair/restart; do not erase queues.
5. Send `POST /v1/rules/EZ%20%E8%A7%86%E9%A2%91%E7%94%9F%E4%BA%A7/resume` with `{}`,
   then `POST /v1/rules/EZ%20%E8%A7%86%E9%A2%91%E7%94%9F%E4%BA%A7/replay` with
   `{"since":"<saved paused.since>"}`. Events arriving during a pause are recorded
   as skipped, not automatically queued on resume. Replay restores those existing
   events once; merely re-emitting their original IDs returns duplicate and does
   not recover them. Inspect `paused.skipped` in the resume response and replay
   results. Never resume a pause that predates this maintenance.
6. Verify original registered projects continue with their existing budgets,
   pending jobs and approval bindings. Waiting-user rows remain waiting. Record
   the new process identities and recovered event IDs; do not turn on scheduling.

Rendering/download caching remains owned by the original production controller. The integration's real probe demonstrates restart/duplicate protection for its own checkpoint; it is not proof of exactly-once behavior of every remote TTS API. A timeout stops the bridge and requires inspection of partial artifacts, not blind replay. Hub workers may be detached: finish/pause active work before shutting down the supervisor.

## Validation commands

```text
python -X utf8 -m pytest tests/test_automation.py tests/test_autopilot.py tests/test_editorial_workflow.py tests/test_post_delivery.py -q
python -X utf8 scripts/automation_acceptance.py --app /absolute/path/to/hub-home/app --out .cache/new-acceptance-run
```

The unattended runner creates a fresh isolated real hub with no notification channels and launches actual subprocess workers. It uses FFmpeg test patterns, not editorial footage. The owner answer in the fault-recovery case is explicitly simulated **only inside that test hub**. Real Feishu verification is separate.

## Mac migration and rollback

For a local storage move, private `project_locations` may map an episode ID to an absolute project directory whose final folder name is that exact ID. Other projects keep using `projects_dir`. Stop at a pending host checkpoint and take the episode lock; copy to a new destination, verify every file hash, relocate live acquisition media paths and verify current audio bindings before updating this mapping. Preserve the old copy and historical records. Do not edit narration/timing merely to change disks. Restart the read-only dashboard after changing bridge code. Drive names stay in private runtime configuration, not portable source defaults.

1. Clone the tested Git commit; recreate Python/Node dependencies and install FFmpeg and the CLI on the Mac.
2. Create fresh local runtime/hub configuration; log in to the CLI on that host. Configure the Mac's project/scratch paths and secret environment locally.
3. Verify the finite public broker separately; the background Codex CLI has no native browser or logged-in session. Reconnect host tools, including the live image-generation tool for GPT covers. Verify download, actual listening/acceptance and Remotion browser execution. Background Notion authorization is separate from this desktop chat.
4. Raster renderer font discovery now includes Mac Noto/PingFang and explicit `REAL_VIDEO_FONT_REGULAR` / `REAL_VIDEO_FONT_BOLD` paths. Configure/test legally distributable Chinese fonts and verify line wrapping. ASS and Remotion still have separate font selection/cache concerns; see the Mac guide. The **whole film renderer is not yet Mac-validated**.
5. Run these short tests, then a real short film; compare fonts, subtitles, timing, colors and playback before enabling any future schedule.
6. Drain Windows jobs before transferring production. Do not assume running CLI sessions or old absolute paths migrate automatically. Stop the Windows Feishu listener before starting Mac's.

Rollback: stop the optional hub/board, preserve runtime data, and use the original production entry points. No original episode content is rewritten by installation. Secrets, browser state, hub database/master key and caches must remain outside Git.
