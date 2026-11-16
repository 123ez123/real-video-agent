"""Isolated ledger/fault tests; no real API or delivery is executed."""
import hashlib
import json
from datetime import datetime, timezone
import pytest
from real_video_agent import briefing_runs as b


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def candidates(n=5):
    return [dict(event_id=f'event-{i}', content_sha256=sha(f'body-{i}'), source_ids=[f's{i}']) for i in range(n)]


def ready(root, edition='morning', at='2026-11-16T00:00:00Z'):
    run = b.ensure_run(root, edition, at)['run']['id']
    b.select_stories(root, run, candidates())
    return run


def complete(root, run):
    for stage in b.STAGES:
        token = b.begin_attempt(root, run, stage)['id']
        b.finish_attempt(root, run, token, receipt_sha256=sha(stage))


def test_timezone_identity_has_explicit_edition():
    assert b.run_identity('morning', '2026-11-15T23:00:00Z') == '2026-11-16-morning'
    assert b.run_identity('evening', '2026-11-16T09:00:00Z') == '2026-11-16-evening'
    with pytest.raises(ValueError): b.run_identity('morning', datetime(2026, 11, 16))
    with pytest.raises(ValueError): b.run_identity('night')


def test_duplicate_trigger_persists_across_instances(tmp_path):
    first = b.ensure_run(tmp_path, 'morning', '2026-11-16T00:00:00Z')
    again = b.ensure_run(tmp_path, 'morning', '2026-11-16T01:00:00Z')
    assert first['created'] and not again['created']
    assert first['run'] == again['run']
    assert b.snapshot(tmp_path)['runs'][first['run']['id']]['scheduled'] is False


def test_duplicates_across_editions_and_explicit_update(tmp_path):
    run = ready(tmp_path); complete(tmp_path, run)
    evening = b.ensure_run(tmp_path, 'evening', '2026-11-16T09:00:00Z')['run']['id']
    rows = candidates()
    assert all(x['reason'] == 'already_covered' for x in b.select_stories(tmp_path, evening, rows)['rejected'])
    rows[0]['content_sha256'] = sha('update')
    assert b.select_stories(tmp_path, evening, rows)['rejected'][0]['reason'] == 'update_requires_explanation'
    rows[0]['update_note'] = 'Independent source verifies a substantive capability update.'
    out = b.select_stories(tmp_path, evening, rows)
    assert len(out['selected']) == 1
    assert out['selected'][0]['updates_run_id'] == run
    assert out['minimum_met'] is False


def test_other_incomplete_run_reserves_story(tmp_path):
    ready(tmp_path)
    evening = b.ensure_run(tmp_path, 'evening', '2026-11-16T09:00:00Z')['run']['id']
    assert b.select_stories(tmp_path, evening, candidates())['rejected'][0]['reason'] == 'reserved_by_incomplete_run'


def test_same_edition_dedup_and_shortfall_blocks_production(tmp_path):
    run = b.ensure_run(tmp_path, 'morning')['run']['id']
    out = b.select_stories(tmp_path, run, [candidates()[0]] * 5)
    assert len(out['selected']) == 1 and len(out['rejected']) == 4
    token = b.begin_attempt(tmp_path, run, 'research')['id']
    b.finish_attempt(tmp_path, run, token, receipt_sha256=sha('research'))
    with pytest.raises(ValueError, match='Insufficient'): b.begin_attempt(tmp_path, run, 'script')


def test_active_attempt_never_runs_twice_or_mutates_selection(tmp_path):
    run = ready(tmp_path); b.begin_attempt(tmp_path, run, 'research')
    with pytest.raises(ValueError): b.begin_attempt(tmp_path, run, 'research')
    with pytest.raises(ValueError): b.select_stories(tmp_path, run, candidates())


@pytest.mark.parametrize('category', ['network', 'credentials', 'materials', 'validation'])
def test_faults_stop_and_require_explicit_recovery(tmp_path, category):
    run = ready(tmp_path); token = b.begin_attempt(tmp_path, run, 'research')['id']
    out = b.fail_attempt(tmp_path, run, token, category, effects_known_absent=True)
    assert out['status'] == 'failed' and out['notification_required']
    with pytest.raises(ValueError): b.begin_attempt(tmp_path, run, 'research')
    b.reconcile_no_effect(tmp_path, run, token, inspection_sha256=sha('inspected'))
    second = b.begin_attempt(tmp_path, run, 'research')['id']
    assert second != token
    assert len(b.snapshot(tmp_path)['runs'][run]['attempts']) == 2


def test_external_network_failure_is_unknown_not_retry(tmp_path):
    run = ready(tmp_path)
    token = b.begin_attempt(tmp_path, run, 'research', may_have_external_effects=True)['id']
    out = b.fail_attempt(tmp_path, run, token, 'network')
    assert out['status'] == 'blocked_unknown'
    with pytest.raises(ValueError): b.begin_attempt(tmp_path, run, 'research')


def test_unknown_outcome_even_readonly_remains_blocked(tmp_path):
    run = ready(tmp_path); token = b.begin_attempt(tmp_path, run, 'research')['id']
    assert b.fail_attempt(tmp_path, run, token, 'unknown_outcome', effects_known_absent=True)['status'] == 'blocked_unknown'


def test_restart_does_not_expire_running_attempt(tmp_path):
    run = ready(tmp_path); token = b.begin_attempt(tmp_path, run, 'research')['id']
    assert b.ensure_run(tmp_path, 'morning', '2026-11-16T10:00:00Z')['run']['status'] == 'running'
    with pytest.raises(ValueError): b.begin_attempt(tmp_path, run, 'research')
    b.reconcile_no_effect(tmp_path, run, token, inspection_sha256=sha('process stopped and no result'))
    assert b.snapshot(tmp_path)['runs'][run]['status'] == 'ready'


def test_order_and_stale_receipts_rejected(tmp_path):
    run = ready(tmp_path)
    with pytest.raises(ValueError): b.begin_attempt(tmp_path, run, 'audio')
    token = b.begin_attempt(tmp_path, run, 'research')['id']
    with pytest.raises(ValueError): b.finish_attempt(tmp_path, run, 'stale', receipt_sha256=sha('r'))
    b.finish_attempt(tmp_path, run, token, receipt_sha256=sha('r'))
    with pytest.raises(ValueError): b.finish_attempt(tmp_path, run, token, receipt_sha256=sha('r'))
    with pytest.raises(ValueError): b.begin_attempt(tmp_path, run, 'research')


def test_current_completed_run_cannot_be_reexecuted(tmp_path):
    run = ready(tmp_path); complete(tmp_path, run)
    assert b.snapshot(tmp_path)['runs'][run]['status'] == 'complete'
    with pytest.raises(ValueError): b.begin_attempt(tmp_path, run, 'delivery')
    assert b.snapshot(tmp_path)['runs'][run]['published'] is False


@pytest.mark.parametrize('bad', ['../../escape', '', 'with space'])
def test_reject_invalid_event_ids(tmp_path, bad):
    run = b.ensure_run(tmp_path, 'morning')['run']['id']
    row = candidates()[0]; row['event_id'] = bad
    with pytest.raises(ValueError): b.select_stories(tmp_path, run, [row])


def test_raw_exception_and_secret_not_accepted_as_error_category(tmp_path):
    run = ready(tmp_path); token = b.begin_attempt(tmp_path, run, 'research')['id']
    with pytest.raises(ValueError): b.fail_attempt(tmp_path, run, token, '401 secret=do-not-store')
    assert 'do-not-store' not in (tmp_path/'ledger.json').read_text()


def test_bad_schema_fails_closed(tmp_path):
    (tmp_path/'ledger.json').write_text(json.dumps({'schema':'other'}))
    with pytest.raises(ValueError): b.ensure_run(tmp_path, 'morning')


def test_lock_contention_does_not_execute_twice(tmp_path):
    from real_video_agent.automation import locked
    ready(tmp_path)
    with locked(tmp_path/'ledger.lock'):
        with pytest.raises(OSError): b.ensure_run(tmp_path, 'evening')


def test_returned_state_cannot_mutate_durable_state(tmp_path):
    run = ready(tmp_path)
    out = b.snapshot(tmp_path); out['runs'][run]['status'] = 'complete'
    assert b.snapshot(tmp_path)['runs'][run]['status'] == 'ready'


def test_uncertain_success_can_be_reused_without_resending(tmp_path):
    run = ready(tmp_path)
    token = b.begin_attempt(tmp_path, run, 'research', may_have_external_effects=True)['id']
    b.fail_attempt(tmp_path, run, token, 'network')
    row = b.reconcile_result(tmp_path, run, token,
        receipt_sha256=sha('existing result'), inspection_sha256=sha('actual inspection'))
    assert row['status'] == 'ready' and len(row['attempts']) == 1
    with pytest.raises(ValueError): b.begin_attempt(tmp_path, run, 'research')
    assert b.begin_attempt(tmp_path, run, 'script')['stage'] == 'script'


def test_false_or_stale_reconciliation_rejected(tmp_path):
    run = ready(tmp_path); token = b.begin_attempt(tmp_path, run, 'research')['id']
    with pytest.raises(ValueError):
        b.reconcile_result(tmp_path, run, token, receipt_sha256='yes', inspection_sha256=sha('i'))
    with pytest.raises(ValueError):
        b.reconcile_no_effect(tmp_path, run, 'old-token', inspection_sha256=sha('i'))


def test_research_before_selection_then_script_freezes_selection(tmp_path):
    run = b.ensure_run(tmp_path, 'morning')['run']['id']
    token = b.begin_attempt(tmp_path, run, 'research')['id']
    assert b.snapshot(tmp_path)['runs'][run]['stories'] == []
    with pytest.raises(ValueError): b.select_stories(tmp_path, run, candidates())
    b.finish_attempt(tmp_path, run, token, receipt_sha256=sha('real research'))
    with pytest.raises(ValueError, match='Insufficient'): b.begin_attempt(tmp_path, run, 'script')
    assert b.select_stories(tmp_path, run, candidates())['minimum_met']
    token = b.begin_attempt(tmp_path, run, 'script')['id']
    b.fail_attempt(tmp_path, run, token, 'validation', effects_known_absent=True)
    b.reconcile_no_effect(tmp_path, run, token, inspection_sha256=sha('inspected'))
    # Even a reconciled failed production attempt freezes the source selection.
    with pytest.raises(ValueError): b.select_stories(tmp_path, run, candidates(6))
    b.begin_attempt(tmp_path, run, 'script')


def test_selection_can_be_refined_before_script_after_research(tmp_path):
    run = ready(tmp_path)
    token = b.begin_attempt(tmp_path, run, 'research')['id']
    b.finish_attempt(tmp_path, run, token, receipt_sha256=sha('research'))
    assert len(b.select_stories(tmp_path, run, candidates(6))['selected']) == 6
    token = b.begin_attempt(tmp_path, run, 'script')['id']
    b.finish_attempt(tmp_path, run, token, receipt_sha256=sha('script'))
    with pytest.raises(ValueError): b.select_stories(tmp_path, run, candidates())

def test_new_process_observes_interrupted_attempt(tmp_path):
    import subprocess,sys,json
    from real_video_agent import briefing_runs as r
    snippet='''
import sys,os
from real_video_agent import briefing_runs as r
row=r.ensure_run(sys.argv[1],'evening', '2026-11-16T12:00:00+00:00')['run']
r.begin_attempt(sys.argv[1],row['id'],'research')
os._exit(17)
'''
    finished=subprocess.run([sys.executable,'-c',snippet,str(tmp_path)],capture_output=True)
    assert finished.returncode==17
    row=r.snapshot(tmp_path)['runs']['2026-11-16-evening']
    assert row['status']=='running'
    import pytest
    with pytest.raises(ValueError):r.begin_attempt(tmp_path,row['id'],'research')
    r.reconcile_no_effect(tmp_path,row['id'],row['attempts'][-1]['id'],inspection_sha256='a'*64)
    assert r.begin_attempt(tmp_path,row['id'],'research')['id']!=row['attempts'][-1]['id']


def partial_audio(root):
    run = ready(root)
    for stage in ('research', 'script'):
        a = b.begin_attempt(root, run, stage)
        b.finish_attempt(root, run, a['id'], receipt_sha256=sha(stage))
    a = b.begin_attempt(root, run, 'audio', may_have_external_effects=True)
    b.fail_attempt(root, run, a['id'], 'validation')
    return run, a


def inspect_partial(root, run, token, **overrides):
    args = dict(inspection_sha256=sha('inspection'), checkpoint_sha256=sha('checkpoint'),
                preserved_artifacts=[dict(artifact_id='segment-0', sha256=sha('cached-audio'))],
                inspection_note='Executor stopped; first segment cache verified; failed alignment response inspected.',
                executor_stopped=True, effects_accounted=True)
    args.update(overrides)
    return b.reconcile_partial(root, run, token, **args)


def test_partial_inspected_recovery_preserves_cache_and_does_not_complete_stage(tmp_path):
    run, a = partial_audio(tmp_path)
    with pytest.raises(ValueError): b.begin_attempt(tmp_path, run, 'audio')
    r = inspect_partial(tmp_path, run, a['id'])
    assert r['status'] == 'ready' and r['notification_required']
    assert r['attempts'][-1]['status'] == 'reconciled_partial'
    with pytest.raises(ValueError): b.begin_attempt(tmp_path, run, 'visuals')
    with pytest.raises(ValueError): b.begin_attempt(tmp_path, run, 'audio', may_have_external_effects=True)
    with pytest.raises(ValueError): b.begin_attempt(tmp_path, run, 'audio', may_have_external_effects=True, resume_checkpoint_sha256=sha('wrong'))
    resumed = b.begin_attempt(tmp_path, run, 'audio', may_have_external_effects=True, resume_checkpoint_sha256=sha('checkpoint'))
    assert resumed['resumes_attempt_id'] == a['id']
    assert resumed['preserved_artifacts'] == r['attempts'][-1]['preserved_artifacts']
    assert not any(x['stage']=='audio' and x['status']=='succeeded' for x in b.snapshot(tmp_path)['runs'][run]['attempts'])
    with pytest.raises(ValueError): b.begin_attempt(tmp_path, run, 'audio')
    b.finish_attempt(tmp_path, run, resumed['id'], receipt_sha256=sha('full-audio'))
    assert b.begin_attempt(tmp_path, run, 'visuals')['stage'] == 'visuals'


@pytest.mark.parametrize('override', [dict(executor_stopped=False), dict(effects_accounted=False),
 dict(inspection_sha256='bad'), dict(checkpoint_sha256='bad'), dict(inspection_note=' '),
 dict(preserved_artifacts=[]), dict(preserved_artifacts=[{'artifact_id':'s','sha256':'bad'}])])
def test_partial_recovery_needs_explicit_inspected_evidence(tmp_path, override):
    run, a = partial_audio(tmp_path)
    with pytest.raises(ValueError): inspect_partial(tmp_path, run, a['id'], **override)
    assert b.snapshot(tmp_path)['runs'][run]['status'] == 'blocked_unknown'
    with pytest.raises(ValueError): b.begin_attempt(tmp_path, run, 'audio')


def test_partial_recovery_cannot_discard_prior_cache_or_resolve_stale_attempt(tmp_path):
    run, a = partial_audio(tmp_path); inspect_partial(tmp_path, run, a['id'])
    with pytest.raises(ValueError): inspect_partial(tmp_path, run, a['id'])
    resumed = b.begin_attempt(tmp_path, run, 'audio', may_have_external_effects=True, resume_checkpoint_sha256=sha('checkpoint'))
    b.fail_attempt(tmp_path, run, resumed['id'], 'unknown_outcome')
    with pytest.raises(ValueError): b.reconcile_no_effect(tmp_path, run, resumed['id'], inspection_sha256=sha('inspect'))
    with pytest.raises(ValueError): inspect_partial(tmp_path, run, resumed['id'], preserved_artifacts=[{'artifact_id':'different','sha256':sha('new')}])
    assert b.snapshot(tmp_path)['runs'][run]['status'] == 'blocked_unknown'
    inspect_partial(tmp_path, run, resumed['id'])
