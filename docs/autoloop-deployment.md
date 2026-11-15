# Optional manual Autoloop integration

This layer dispatches existing production jobs; it does not replace `autopilot`, the audio gates, visual review or post-delivery checks. It does not install a production timer, publish videos, or enable paid services. The default dashboard is read-only and loopback-only.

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
- `dashboard_port`: local read-only board. `scheduled_production` must remain false in this integration.

The current trial runtime allows two model attempts per project, with the locally supported `gpt-5.6-luna`. This is an integration test limit, insufficient for a complete multi-job video. Raise a future project's budget only deliberately; do not repeatedly retry unavailable accounts/tools. The model's quality is still subject to existing evidence/editorial gates.

## Feishu

Use official `lark-cli config init --new` to configure a dedicated app. Obtain minimal user identity authorization (`contact:user.base:readonly`), enable robot capability and subscribe to `card.action.trigger` using the app's official setup flow. Then:

```text
python -X utf8 -m real_video_agent.automation configure-feishu
```

This reads the authenticated owner's open_id locally, creates a channel key without printing it, sets that owner as the answerer whitelist, and adds the Feishu channel to the video rules. Restart the hub after channel configuration changes. No credentials or identity records go into Git. Keep only one live callback listener per Feishu app: use a different app or no Feishu channel for Windows development after Mac takes over production.

Feishu cards route through the upstream authenticated callback/ref checks. The bridge additionally binds decisions to a job and current input hashes and commits the accepted decision before advancing. An old decision cannot approve changed audio. Audio acceptance means the user explicitly says they listened and accepts that exact track; it does not invent model listening. Free-text changes pause the task for review; they are never executed as shell commands.

Audio files are currently played from the local board. Mobile audio/video attachment delivery is **not implemented**; do not click audio approval without access to the actual current recording. Feishu is a decision channel, not a task dashboard.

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
3. Reconnect browser/tools. Verify download, screenshots, real listening capability or human acceptance, and Remotion browser execution. Background Notion authorization is separate from this desktop chat.
4. Existing renderer font discovery currently includes Windows/Linux paths. Before making films on Mac, configure/test a common legally distributable Chinese font and verify line wrapping. The integration itself has no fixed Windows executable paths in its committed configuration, but the **whole film renderer is not yet Mac-validated**.
5. Run these short tests, then a real short film; compare fonts, subtitles, timing, colors and playback before enabling any future schedule.
6. Drain Windows jobs before transferring production. Do not assume running CLI sessions or old absolute paths migrate automatically. Stop the Windows Feishu listener before starting Mac's.

Rollback: stop the optional hub/board, preserve runtime data, and use the original production entry points. No original episode content is rewritten by installation. Secrets, browser state, hub database/master key and caches must remain outside Git.
