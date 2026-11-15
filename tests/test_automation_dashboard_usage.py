import json

import pytest

from real_video_agent import automation as a
from real_video_agent import automation_dashboard as dashboard
from real_video_agent import automation_usage


@pytest.fixture
def runtime(tmp_path):
    a.initialize(tmp_path, tmp_path/'hub')
    return tmp_path


def test_dashboard_exposes_stage_aggregates_and_keeps_unknowns_explicit(runtime, monkeypatch):
    row = a.register(runtime, 'usage-one', 'Usage topic')
    project = a.project_dir(runtime, row['id'])
    ledger = project/'flow/usage.jsonl'
    automation_usage.record_event(
        ledger, project_id=row['id'], job_id='j1', stage='research', attempt=1,
        kind='model_call', provider='codex_cli', model='gpt-example', count=0,
        elapsed_seconds=12.5, input_tokens=100, input_cached_tokens=40,
        output_tokens=20, currency_unknown_reason='not exposed',
        metadata={'outcome': 'success'})
    automation_usage.record_event(
        ledger, project_id=row['id'], job_id='j1', stage='research', attempt=1,
        kind='model_call', provider='codex_cli', model='gpt-example', count=1,
        elapsed_seconds=None, input_tokens=None, input_cached_tokens=None,
        output_tokens=None, token_unknown_reason='CLI omitted usage',
        currency_unknown_reason='not exposed', metadata={'outcome': 'success'})
    monkeypatch.setattr(a, 'hub', lambda *args, **kwargs: {'runs': []})

    shown = dashboard.snapshot(runtime)['jobs'][0]
    research = shown['usage']['by_stage']['research']
    total = shown['usage']['total']
    assert shown['usage']['recorded'] is True
    assert research['model_calls'] == 1
    assert research['elapsed_seconds_known_total'] == 12.5
    assert research['elapsed_seconds_unknown_count'] == 1
    assert total['input_tokens_known_total'] == 100
    assert total['input_tokens_unknown_count'] == 1
    assert total['input_cached_tokens_known_total'] == 40
    assert total['output_tokens_unknown_count'] == 1
    assert shown['usage']['models'] == ['gpt-example']
    assert 'prompt' not in json.dumps(shown).lower()
    assert 'private owner' not in json.dumps(shown).lower()


def test_dashboard_legacy_model_event_without_count_is_one_attempt(runtime, monkeypatch):
    row = a.register(runtime, 'legacy-usage', 'Legacy usage topic')
    project = a.project_dir(runtime, row['id'])
    automation_usage.record_event(project/'flow/usage.jsonl', project_id=row['id'],
        job_id='j1', stage='research', attempt=1, kind='model_call', model='old-cli')
    monkeypatch.setattr(a, 'hub', lambda *args, **kwargs: {'runs': []})
    shown = dashboard.snapshot(runtime)['jobs'][0]
    assert shown['usage']['total']['model_calls'] == 1


def test_dashboard_marks_missing_historical_ledger_unrecorded(runtime, monkeypatch):
    row = a.register(runtime, 'old-one', 'Old topic')
    monkeypatch.setattr(a, 'hub', lambda *args, **kwargs: {'runs': []})
    shown = dashboard.snapshot(runtime)['jobs'][0]
    assert shown['usage'] == {'recorded': False}


def test_dashboard_states_and_copy_are_explicit():
    ui = dashboard.STATIC/'app.js'
    source = ui.read_text(encoding='utf-8')
    assert "retry_wait:'等待重试'" in source
    assert "feedback_queued:'反馈待处理'" in source
    assert '后台 CLI 调用（不含本对话）' in source
    assert '历史项目未记录用量；未知，不按零成本计算。' in source
    assert '金额未知' in source
