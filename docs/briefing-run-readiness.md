# Private briefing run ledger: scope and integration

`real_video_agent.briefing_runs` is an opt-in persistent ledger. It creates no
timer, executes no network/API operation, sends no notification and publishes
nothing. Its tests are isolated fault simulations, not live operational proof.
The existing host/editorial/visual/listening gates remain authoritative.

## Minimal integration

1. Select a durable private storage directory outside version control. Call
   `ensure_run(root, edition, aware_timestamp)` before work. The run identity is
   local date in **Asia/Shanghai** plus explicit morning/evening. A repeated
   trigger returns the existing record, not permission to run again. The caller
   decides the trigger time separately; no 07:00/17:00 schedule is installed.
2. Research candidate identity across sources. `select_stories` accepts semantic
   `event_id`, verified `content_sha256`, `source_ids`; use the same identity for
   reposts. It rejects an event reserved by another incomplete edition or already
   covered content. A different digest requires an explicit sourced `update_note`.
   This is a contract, not semantic truth verification: title changes or arbitrary
   new IDs must not evade host research. Research may begin with no selected
   events. After its receipt is recorded, select/refine stories before starting
   script production; at least five are required from the script stage onward.
   Selection cannot change while an attempt runs or after any non-research
   attempt has begun, including a failed one. Never pad. IDs should not encode
   personal or secret data.
3. Before each `research/script/audio/visuals/render/review/delivery` operation,
   call `begin_attempt`, declare `may_have_external_effects=True` for TTS, uploads,
   messages and other ambiguous external work, and retain the attempt token.
   Each stage must complete before the next. Successful receipt hashes are
   supplied only after verifying actual files/provider receipts. Nothing in the
   ledger validates editorial quality, real listening, or visual aesthetics.
4. `finish_attempt` binds a current result receipt. Completed stages cannot run
   again; completion of the last stage records event coverage but not publication
   or user acceptance. Use a fresh revision workflow outside this minimal ledger
   when deliberately changing a completed edition, rather than clearing history.
5. `fail_attempt` takes only bounded categories: network, credentials, materials,
   validation, unknown_outcome. Never pass raw exception text that may include
   credentials. Every failure stops and marks `notification_required`; the host
   must actually deliver an authorized alert and retain its delivery evidence.
   The flag alone does not mean a notification was sent.
6. Crash/restart does **not** expire or steal a running attempt. Inspect the old
   executor and artifacts/receipts first. If stopped and no external effect,
   `reconcile_no_effect` with inspection evidence permits a new token, preserving
   history. If an output/send already succeeded, `reconcile_result` registers its
   verified receipt without repeating the operation. Uncertain outcomes stay
   blocked. This ledger does not kill processes or inspect providers itself.

Mutations are serialized with the repository OS file lock and atomic fsync+rename
JSON writes. A lock conflict fails closed; no external work should precede a
successful `begin_attempt`. Returned objects are detached from durable state.

## Boundaries before scheduling

- Integrate the caller: standalone unit tests do not prove the real host invokes
  this ledger or follows receipt/inspection contracts.
- Use a run volume that survives cloud restarts; test that exact environment,
  credential injection, worker recovery and delivery channel.
- Verify a fresh full news edition in the approved MG style, including continuous
  non-subtitle movement, sources, timestamps, rights and real audio review rules.
- Exercise transient source failure, expired key, insufficient material, process
  interruption, duplicate trigger and uncertain outgoing delivery. No unbounded
  retry exists here; host retries need finite per-stage/whole-run budgets.
- History retention, explicit abandonment/release of an incomplete event
  reservation, editorial revisions and cross-machine distributed locking are not
  implemented. An incomplete run deliberately keeps its reservations until it is
  resolved; do not delete history to force a new run.

This module is not proof that scheduled production is enabled or stable. There
are no real service calls in its tests and no change to existing timer settings.
