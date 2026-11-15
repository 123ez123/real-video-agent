"""Protocol tests for resuming evidence-blocked worker checkpoints."""
import json
import wave

import pytest

from real_video_agent import automation as automation, automation_continuation as continuation, autopilot
from real_video_agent.download_support import digest, write_json


def blocked_project(tmp_path, *, kind='research', classification='evidence_insufficient', summary=None):
    project = tmp_path / 'project'; (project / 'flow/jobs').mkdir(parents=True)
    state = {'schema': 'keyword-to-film/v1', 'stage': kind, 'pending': None, 'history': [], 'rounds': {},
             'max_rounds': 5, 'status': 'running', 'keywords': 'Fixture research', 'as_of_date': '2026-11-15',
             'project_calls': 9}
    job = autopilot.request(project, state, kind, {'contract': 'original request'})['pending']
    state_path = project / 'flow/state.json'
    report_dir = project / f'flow/worker-attempts/{job["id"]}/0001'; report_dir.mkdir(parents=True)
    report_path = report_dir / 'attempt.json'
    write_json(report_path, {'schema': 'background-tool-attempt/v1', 'status': 'blocked',
        'classification': classification,
        'summary': summary or 'Only one original source was verified; two independent evidence sources are missing.',
        'pending_sha256': automation.fingerprint(job), 'controller_sha256': digest(state_path),
        'timed_out': False, 'retry_safe': False})
    return project, job, report_path


def test_research_evidence_gap_creates_new_research_job_without_accepting_blocked_result(tmp_path, monkeypatch):
    project, old_job, report = blocked_project(tmp_path)
    old_request = project / f'flow/jobs/{old_job["id"]}-request.json'
    old_request_sha, report_sha = digest(old_request), digest(report)
    original_sources = {'sources': [{'id': 'old', 'title': 'preserve'}]}
    (project / 'research').mkdir()
    write_json(project / 'research/evidence.json', original_sources)
    monkeypatch.setattr(autopilot, 'submit', lambda *_: pytest.fail('Blocked is never a submit result'))
    plan = continuation.propose(project, report)
    assert plan['next_kind'] == 'research'
    assert plan['payload']['continuation']['id'] == plan['plan_id']
    record = continuation.apply(project, plan)
    state = autopilot.read(project / 'flow/state.json')
    assert record['status'] == 'applied' and state['pending']['kind'] == 'research'
    assert state['pending']['id'] != old_job['id']
    assert state['rounds']['research'] == 2 and state['project_calls'] == 9
    assert state['pending']['payload']['continuation']['specific_gap'] in plan['specific_gap']
    contract = state['pending']['payload']['contract']
    assert 'at least two' in contract and 'evidence_map schema' in contract
    assert digest(old_request) == old_request_sha and digest(report) == report_sha
    assert json.loads((project / 'research/evidence.json').read_text()) == original_sources
    assert not (project / f'flow/worker-attempts/{old_job["id"]}/0001/result.json').exists()
    assert continuation.apply(project, plan)['new_job_id'] == record['new_job_id']
    assert len(list((project / 'flow/jobs').glob('*-request.json'))) == 2


@pytest.mark.parametrize('kind', ['draft', 'inspect'])
def test_reviewed_gap_routes_to_supplement_with_specific_gap(tmp_path, kind):
    project, _, report = blocked_project(tmp_path, kind=kind, classification='material_shortage',
        summary='Draft lacks a verified demonstration clip for the main claim.')
    plan = continuation.propose(project, report)
    assert plan['next_kind'] == 'supplement'
    result = continuation.apply(project, plan)
    job = autopilot.read(project / 'flow/state.json')['pending']
    assert result['new_kind'] == 'supplement'
    assert 'verified demonstration clip' in job['payload']['continuation']['specific_gap']
    assert 'Do not rewrite brief.json, script.json' in job['payload']['contract']


@pytest.mark.parametrize('classification', ['authentication', 'quota', 'timeout', 'network_transient', 'worker_failed'])
def test_non_evidence_blockers_never_propose_more_research(tmp_path, classification):
    project, _, report = blocked_project(tmp_path, classification=classification)
    original_state = digest(project / 'flow/state.json')
    with pytest.raises(ValueError, match='current evidence/material shortage'):
        continuation.propose(project, report)
    assert digest(project / 'flow/state.json') == original_state


def test_stale_attempt_and_budget_exhaustion_are_rejected_without_reset(tmp_path):
    project, job, report = blocked_project(tmp_path)
    state = autopilot.read(project / 'flow/state.json')
    state['rounds']['research'] = state['max_rounds']
    autopilot.save(project, state, 'budget used')
    # The previous report is now stale against the current controller state.
    with pytest.raises(ValueError): continuation.propose(project, report)
    state = autopilot.read(project / 'flow/state.json')
    state['rounds']['research'] = 1
    autopilot.save(project, state, 'restore protocol budget')
    state = autopilot.read(project / 'flow/state.json'); state['rounds']['research'] = state['max_rounds']
    autopilot.save(project, state, 'exhaust research budget')
    # Rebind only the report's controller snapshot; the pending job is unchanged.
    attempt = autopilot.read(report); attempt['controller_sha256'] = digest(project / 'flow/state.json')
    write_json(report, attempt)
    with pytest.raises(ValueError, match='max_rounds'):
        continuation.propose(project, report)
    assert autopilot.read(project / 'flow/state.json')['rounds']['research'] == 5


def test_report_must_be_specific_current_and_under_current_job(tmp_path):
    project, job, report = blocked_project(tmp_path, summary='Not enough evidence.')
    with pytest.raises(ValueError, match='specific'):
        continuation.propose(project, report)
    outside = tmp_path / 'attempt.json'; write_json(outside, autopilot.read(report))
    with pytest.raises(ValueError, match='inside the project'):
        continuation.propose(project, outside)
    state = autopilot.read(project / 'flow/state.json')
    state['pending'] = {**job, 'id': 'new'}
    autopilot.save(project, state, 'stale pending job')
    with pytest.raises(ValueError): continuation.propose(project, report)


def test_stale_research_inputs_after_proposal_are_rejected(tmp_path):
    project, _, report = blocked_project(tmp_path)
    (project / 'research').mkdir()
    write_json(project / 'research/evidence.json', {'sources': [{'id': 's1'}]})
    plan = continuation.propose(project, report)
    write_json(project / 'research/evidence.json', {'sources': [{'id': 's1'}, {'id': 's2'}]})
    with pytest.raises(ValueError, match='changed after continuation proposal'):
        continuation.apply(project, plan)
    assert autopilot.read(project / 'flow/state.json')['pending']['id'] == plan['previous_job_id']


@pytest.mark.parametrize('crash_point', ['after_request_file', 'after_state_commit'])
def test_interrupted_apply_recovers_one_continuation_request(tmp_path, monkeypatch, crash_point):
    project, _, report = blocked_project(tmp_path)
    plan = continuation.propose(project, report)
    real_save = autopilot.save
    real_write_json = continuation.write_json
    if crash_point == 'after_request_file':
        def crash_save(root, state, event, **details):
            if event == 'tool_job_requested' and state.get('pending', {}).get('payload', {}).get('continuation', {}).get('id'):
                raise OSError('simulated crash after new request file')
            return real_save(root, state, event, **details)
        monkeypatch.setattr(autopilot, 'save', crash_save)
        with pytest.raises(OSError, match='new request file'):
            continuation.apply(project, plan)
        monkeypatch.setattr(autopilot, 'save', real_save)
    else:
        def crash_write(path, value):
            if value.get('status') == 'applied':
                raise OSError('simulated crash after controller state commit')
            return real_write_json(path, value)
        monkeypatch.setattr(continuation, 'write_json', crash_write)
        with pytest.raises(OSError, match='state commit'):
            continuation.apply(project, plan)
        monkeypatch.setattr(continuation, 'write_json', real_write_json)
    recovered = continuation.apply(project, plan)
    state = autopilot.read(project / 'flow/state.json')
    assert recovered['status'] == 'applied' and state['pending']['kind'] == 'research'
    assert len(list((project / 'flow/jobs').glob('*-request.json'))) == 2
    assert state['rounds']['research'] == 2


def test_supplement_preserves_already_approved_audio_bytes(tmp_path):
    project, _, report = blocked_project(tmp_path, kind='draft', classification='material_shortage')
    (project / 'episode.json').write_text(json.dumps({'require_audio_review': True}), encoding='utf-8')
    (project / 'voice').mkdir()
    (project / 'research').mkdir(exist_ok=True)
    (project / 'script.json').write_text('{"voice":"unchanged"}', encoding='utf-8')
    with wave.open(str(project / 'voice/narration.wav'), 'wb') as stream:
        stream.setnchannels(1); stream.setsampwidth(2); stream.setframerate(8000); stream.writeframes(b'\0\0' * 800)
    write_json(project / 'voice/timing.json', {'sha256': digest(project / 'voice/narration.wav'), 'total_duration_seconds': .1})
    from real_video_agent.editorial_gates import audio_packet
    packet = audio_packet(project)
    write_json(project / 'research/audio-review.json', {'sha256': packet['sha256'], 'reviewer': 'fixture-owner',
        'verdict': 'pass', 'issues': [], 'listening_method': 'user_acceptance', 'user_acceptance': True,
        'approval_note': 'fixture; no real listening claim'})
    paths = ['script.json', 'voice/narration.wav', 'voice/timing.json', 'research/audio-review.json']
    before = {name: digest(project / name) for name in paths}
    plan = continuation.propose(project, report)
    assert plan['inputs']['approved_audio']['packet_sha256'] == packet['sha256']
    continuation.apply(project, plan)
    assert {name: digest(project / name) for name in paths} == before
    assert 'Keep its script, timing, narration bytes' in autopilot.read(project / 'flow/state.json')['pending']['payload']['contract']

