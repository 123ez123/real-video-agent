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

For explicitly paused/error tasks, fix the cause and run `automation resume <id>`. This preserves spent budget and files. Do not run the old direct CLI on the **same episode** while the bridge is active; bridge OS locks exclude other bridge writers, not arbitrary external programs. You can continue using the old entry points for separate episodes, or stop the bridge before taking over an episode manually.

Rendering/download caching remains owned by the original production controller. The integration's real probe demonstrates restart/duplicate protection for its own checkpoint; it is not proof of exactly-once behavior of every remote TTS API. A timeout stops the bridge and requires inspection of partial artifacts, not blind replay. Hub workers may be detached: finish/pause active work before shutting down the supervisor.

## Validation commands

```text
python -X utf8 -m pytest tests/test_automation.py tests/test_autopilot.py tests/test_editorial_workflow.py tests/test_post_delivery.py -q
python -X utf8 scripts/automation_acceptance.py --app /absolute/path/to/hub-home/app --out .cache/new-acceptance-run
```

The unattended runner creates a fresh isolated real hub with no notification channels and launches actual subprocess workers. It uses FFmpeg test patterns, not editorial footage. The owner answer in the fault-recovery case is explicitly simulated **only inside that test hub**. Real Feishu verification is separate.

## Mac migration and rollback

1. Clone the tested Git commit; recreate Python/Node dependencies and install FFmpeg and the CLI on the Mac.
2. Create fresh local runtime/hub configuration; log in to the CLI on that host. Configure the Mac's project/scratch paths and secret environment locally.
3. Reconnect browser/tools. Verify download, screenshots, real listening capability or human acceptance, and Remotion browser execution. Background Notion authorization is separate from this desktop chat.
4. Existing renderer font discovery currently includes Windows/Linux paths. Before making films on Mac, configure/test a common legally distributable Chinese font and verify line wrapping. The integration itself has no fixed Windows executable paths in its committed configuration, but the **whole film renderer is not yet Mac-validated**.
5. Run these short tests, then a real short film; compare fonts, subtitles, timing, colors and playback before enabling any future schedule.
6. Drain Windows jobs before transferring production. Do not assume running CLI sessions or old absolute paths migrate automatically. Stop the Windows Feishu listener before starting Mac's.

Rollback: stop the optional hub/board, preserve runtime data, and use the original production entry points. No original episode content is rewritten by installation. Secrets, browser state, hub database/master key and caches must remain outside Git.
