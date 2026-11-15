import json

import pytest

from real_video_agent import automation_metrics, automation_usage as usage


def test_append_events_aggregate_by_stage_and_preserve_unknown(tmp_path):
    ledger = tmp_path/'usage.jsonl'
    usage.record_event(ledger, project_id='p', job_id='j', stage='research',
                       attempt=1, kind='codex_cli', provider='openai', model='m',
                       input_tokens=120, input_cached_tokens=30, output_tokens=22,
                       elapsed_seconds=4.5)
    usage.record_event(ledger, project_id='p', job_id='j', stage='research',
                       attempt=2, kind='codex_cli_retry', provider='openai', model='m',
                       input_tokens=None, input_cached_tokens=None, output_tokens=None,
                       token_unknown_reason='CLI returned no usage', elapsed_seconds=2,
                       count=1, bytes=None, bytes_unknown_reason='not measured')

    result = usage.aggregate(ledger)
    research = result['research']
    assert research['input_tokens_known_total'] == 120
    assert research['input_tokens_unknown_count'] == 1
    assert research['input_tokens_unknown_reasons'] == ['CLI returned no usage']
    assert research['output_tokens_known_total'] == 22
    assert research['output_tokens_unknown_count'] == 1
    assert research['elapsed_seconds_known_total'] == 6.5
    assert research['attempts'] == 2
    assert result['total'] == research
    assert len(usage.read_events(ledger)) == 2


def test_unobservable_host_usage_is_not_zero(tmp_path):
    ledger = tmp_path/'usage.jsonl'
    usage.record_unobservable(ledger, project_id='p', job_id='j', stage='draft', attempt=1)
    event = usage.read_events(ledger)[0]
    assert event['observable'] is False
    assert event['input_tokens'] is None and event['output_tokens'] is None
    assert event['token_unknown_reason'] == 'usage not exposed by host/subagent'
    total = usage.aggregate(ledger)['total']
    assert total['input_tokens_known_total'] == 0
    assert total['input_tokens_unknown_count'] == 1
    assert total['unobservable_events'] == 1


def test_measure_records_elapsed_and_error_then_reraises(tmp_path):
    ledger = tmp_path/'usage.jsonl'
    with pytest.raises(RuntimeError):
        with usage.measure(ledger, project_id='p', job_id='j', stage='render',
                           attempt=1, kind='render', count=1):
            raise RuntimeError('failed')
    event = usage.read_events(ledger)[0]
    assert event['elapsed_seconds'] >= 0
    assert event['metadata'] == {'outcome': 'error'}


def test_codex_jsonl_usage_parser_extracts_only_completed_turns():
    stream = '\n'.join([
        json.dumps({'type': 'item.completed', 'usage': {'input_tokens': 9}}),
        json.dumps({'type': 'turn.completed', 'usage': {
            'input_tokens': 120, 'cached_input_tokens': 30, 'output_tokens': 22}}),
        json.dumps({'type': 'turn.completed', 'usage': {'output_tokens': 4}}),
        'not json',
    ])
    rows = usage.parse_codex_usage(stream)
    assert rows == [
        {'input_tokens': 120, 'input_cached_tokens': 30, 'output_tokens': 22,
         'token_unknown_reason': None},
        {'input_tokens': None, 'input_cached_tokens': None, 'output_tokens': 4,
         'token_unknown_reason': 'turn.completed usage omitted token field'},
    ]


def test_prompt_or_unknown_metadata_fields_are_rejected(tmp_path):
    kwargs = dict(project_id='p', job_id='j', stage='x', attempt=1, kind='cli')
    with pytest.raises(ValueError):
        usage.record_event(tmp_path/'usage.jsonl', **kwargs, metadata={'prompt': 'secret'})
    with pytest.raises(ValueError):
        usage.record_event(tmp_path/'usage.jsonl', **kwargs, elapsed_seconds=-1)


def test_worker_attempt_usage_import_is_idempotent_and_keeps_partial_unknown(tmp_path):
    project = tmp_path/'p'; project.mkdir()
    folder = project/'flow/worker-attempts/job/0001'; folder.mkdir(parents=True)
    stdout = folder/'events.jsonl'
    stdout.write_text('\n'.join([
        json.dumps({'type':'turn.completed','usage':{'input_tokens':100,'cached_input_tokens':20,'output_tokens':10}}),
        json.dumps({'type':'item.started','item':{'type':'command_execution'}}),
    ]), encoding='utf-8')
    attempt_path = folder/'attempt.json'
    attempt_path.write_text(json.dumps({
        'status':'started', 'model':'fixture-model', 'started_at':'2026-11-15T00:00:00+00:00',
        'stdout_path':stdout.relative_to(project).as_posix(),
    }), encoding='utf-8')
    ledger = project/'flow/usage.jsonl'

    result = usage.import_worker_attempt(ledger, project=project, attempt_path=attempt_path,
                                         project_id='p', job_id='job', stage='research')
    again = usage.import_worker_attempt(ledger, project=project, attempt_path=attempt_path,
                                        project_id='p', job_id='job', stage='research')

    rows = usage.read_events(ledger)
    assert result['imported'] == 2 and again['imported'] == 0
    assert len(rows) == 2
    assert sum(row['count'] or 0 for row in rows) == 1
    assert rows[0]['input_tokens'] == 100 and rows[0]['output_tokens'] == 10
    assert rows[1]['input_tokens'] is None and rows[1]['output_tokens'] is None
    assert 'interrupted' in rows[1]['token_unknown_reason']


def test_worker_attempt_with_no_usage_records_one_unknown_attempt(tmp_path):
    project = tmp_path/'p'; project.mkdir()
    folder = project/'flow/worker-attempts/job/0002'; folder.mkdir(parents=True)
    (folder/'events.jsonl').write_text('', encoding='utf-8')
    attempt_path = folder/'attempt.json'
    attempt_path.write_text(json.dumps({'status':'failed', 'model':'fixture-model',
        'started_at':'2026-11-15T00:00:00+00:00', 'finished_at':'2026-11-15T00:00:01+00:00',
        'elapsed_seconds':1, 'stdout_path':'flow/worker-attempts/job/0002/events.jsonl'}), encoding='utf-8')
    result = usage.import_worker_attempt(project/'flow/usage.jsonl', project=project,
        attempt_path=attempt_path, project_id='p', job_id='job', stage='research')
    row = usage.read_events(project/'flow/usage.jsonl')[0]
    assert result['imported'] == 1 and row['count'] == 1
    assert row['input_tokens'] is None and row['output_tokens'] is None
    assert 'no completed turn usage' in row['token_unknown_reason']


def test_worker_attempt_import_respects_project_opt_in(tmp_path):
    project = tmp_path/'p'; project.mkdir()
    folder = project/'flow/worker-attempts/job/0001'; folder.mkdir(parents=True)
    (folder/'events.jsonl').write_text(json.dumps({'type':'turn.completed','usage':
        {'input_tokens':5,'output_tokens':2}}), encoding='utf-8')
    attempt_path = folder/'attempt.json'
    attempt_path.write_text(json.dumps({'status':'result_ready','model':'fixture',
        'started_at':'2026-11-15T00:00:00+00:00','finished_at':'2026-11-15T00:00:01+00:00',
        'stdout_path':'flow/worker-attempts/job/0001/events.jsonl'}), encoding='utf-8')
    episode = project/'episode.json'; episode.write_text('{}', encoding='utf-8')
    assert automation_metrics.record_worker_attempt(project,'job','research',attempt_path)['enabled'] is False
    assert not (project/'flow/usage.jsonl').exists()
    result = automation_metrics.record_worker_attempt(project,'job','research',attempt_path,usage_enabled=True)
    assert result['imported'] == 1
    assert usage.read_events(project/'flow/usage.jsonl')[0]['input_tokens'] == 5


def test_worker_attempt_import_recognizes_existing_legacy_usage_rows(tmp_path):
    project = tmp_path/'p'; project.mkdir()
    folder = project/'flow/worker-attempts/job/0001'; folder.mkdir(parents=True)
    (folder/'events.jsonl').write_text(json.dumps({'type':'turn.completed','usage':
        {'input_tokens':5,'output_tokens':2}}), encoding='utf-8')
    attempt_path = folder/'attempt.json'
    attempt_path.write_text(json.dumps({'status':'result_ready','model':'fixture',
        'started_at':'2026-11-15T00:00:00+00:00','finished_at':'2026-11-15T00:00:01+00:00',
        'stdout_path':'flow/worker-attempts/job/0001/events.jsonl'}), encoding='utf-8')
    ledger = project/'flow/usage.jsonl'
    usage.record_event(ledger, project_id='p', job_id='job', stage='research', attempt=1,
        kind='model_call', model='fixture', started_at='2026-11-15T00:00:00+00:00',
        ended_at='2026-11-15T00:00:01+00:00', count=1, input_tokens=5, output_tokens=2)
    result = usage.import_worker_attempt(ledger, project=project, attempt_path=attempt_path,
        project_id='p', job_id='job', stage='research')
    assert result['imported'] == 0
    assert len(usage.read_events(ledger)) == 1


def test_worker_attempt_does_not_duplicate_legacy_unknown_usage(tmp_path):
    project = tmp_path/'p'; project.mkdir()
    folder = project/'flow/worker-attempts/job/0001'; folder.mkdir(parents=True)
    (folder/'events.jsonl').write_text('', encoding='utf-8')
    attempt_path = folder/'attempt.json'
    attempt_path.write_text(json.dumps({'status':'failed','model':'fixture',
        'started_at':'2026-11-15T00:00:00+00:00','finished_at':'2026-11-15T00:00:01+00:00',
        'stdout_path':'flow/worker-attempts/job/0001/events.jsonl'}), encoding='utf-8')
    ledger = project/'flow/usage.jsonl'
    usage.record_event(ledger, project_id='p', job_id='job', stage='research', attempt=1,
        kind='model_call', model='fixture', started_at='2026-11-15T00:00:00+00:00',
        ended_at='2026-11-15T00:00:01+00:00', count=1, token_unknown_reason='CLI omitted usage')
    result = usage.import_worker_attempt(ledger, project=project, attempt_path=attempt_path,
        project_id='p', job_id='job', stage='research')
    assert result['imported'] == 0
    assert len(usage.read_events(ledger)) == 1
