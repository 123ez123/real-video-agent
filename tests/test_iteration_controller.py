"""Controller routing tests, not assertions that byte fixtures are quality media.

Comparison is stubbed deliberately; the separate iteration-gate tests exercise
its evidence checks. Here real request/result files and state transitions run.
"""
from copy import deepcopy

import pytest

from real_video_agent import autopilot as flow, iteration_gate, claim_attribution
from real_video_agent.download_support import digest,write_json


def pending_review(root, *, flag=True):
    state=flow.start(root,'Independent iteration topic','2026-11-13')
    config=flow.read(root/'episode.json')
    if flag is not None:config['enforce_iteration_gate']=flag
    write_json(root/'episode.json',config)
    state.update(stage='render',pending=None,status='running')
    (root/'rendered').mkdir()
    film=root/'rendered/one-minute-final.mp4'
    film.write_bytes(b'Controller-only fixture, not decoded or listened media')
    sha=digest(film)
    write_json(root/'rendered/qa.json',dict(passed=True,sha256=sha,test_fixture_only=True))
    write_json(root/'rendered/timeline.json',dict(shots=[],test_fixture_only=True))
    write_json(root/'research/host-note.json',dict(note='Host protocol artifact fixture'))
    write_json(root/'revision.json',dict(parent_project=str(root.parent/'parent'),objectives=['Preserve complete original sound']))
    job=flow.request(root,state,'review',dict(sha256=sha,contract='Controller test fixture'))['pending']
    review=dict(sha256=sha,verdict='pass',claim_visual_match=True,source_labels=True,
                screenshots_readable=True,narrative_complete=True,no_padding=True,
                viewer_review=dict(watched_with_sound=True, opening_observation='00:01 opening fixture',
                    audiovisual_observation='00:02 audiovisual fixture',
                    logic_observation='00:03 logic fixture', ending_observation='00:04 ending fixture'))
    result=dict(job_id=job['id'],status='done',worker='active_agent',summary='Protocol fixture, not a real quality assessment',
                artifacts=['research/host-note.json'],review=review)
    return job,result


def test_failed_iteration_gate_archives_current_film_and_routes_to_real_repair_job(tmp_path,monkeypatch):
    root=tmp_path/'current';job,result=pending_review(root)
    sha=result['review']['sha256'];calls=[]
    gate=dict(upward_confirmed=False,technical_non_regression=True,
              editorial_issues=['The claimed improvement lacks bound visual evidence'])
    def compare(parent,current,objectives):
        saved=flow.read(root/f'flow/jobs/{job["id"]}-result.json')
        assert saved['artifact_sha256']['research/host-note.json']==digest(root/'research/host-note.json')
        calls.append((parent,current,objectives))
        return deepcopy(gate)
    monkeypatch.setattr(iteration_gate,'compare_revision',compare)
    state=flow.submit(root,result)
    assert len(calls)==1 and calls[0][1]==root
    assert calls[0][2]==['Preserve complete original sound']
    assert state['stage']=='repair' and state['status']=='running' and state['pending'] is None
    assert 'output' not in state
    assert state['repair_issues'][0]['stage']=='iteration_gate'
    assert gate['editorial_issues'][0] in state['repair_issues'][0]['message']
    archive=root/f'flow/revisions/{job["id"]}-gate'
    assert digest(archive/'one-minute-final.mp4')==sha
    assert flow.read(archive/'iteration-gate.json')==gate
    assert (archive/'qa.json').is_file() and (archive/'timeline.json').is_file()
    assert flow.read(root/'research/iteration-gate.json')==gate
    state=flow.advance(root)
    assert state['pending']['kind']=='repair' and state['status']=='awaiting_agent_tools'
    assert state['pending']['payload']['issues'][0]['report']=='research/iteration-gate.json'
    (root/'rendered/one-minute-final.mp4').write_bytes(b'next attempt fixture')
    assert digest(archive/'one-minute-final.mp4')==sha
    with pytest.raises(ValueError,match='Stale'):flow.submit(root,result)


def test_technical_gate_error_is_an_actionable_repair_reason(tmp_path,monkeypatch):
    root=tmp_path/'current';job,result=pending_review(root)
    monkeypatch.setattr(iteration_gate,'compare_revision',lambda *args:dict(
        upward_confirmed=False,technical_non_regression=False,error='Original window source range was shortened',editorial_issues=[]))
    state=flow.submit(root,result)
    assert state['stage']=='repair'
    assert state['repair_issues'][0]['message']=='Original window source range was shortened'
    assert state['history'][-1]['event']=='iteration_gate_rejected'


def test_confirmed_gate_allows_completion_only_after_review_protocol(tmp_path,monkeypatch):
    root=tmp_path/'current';job,result=pending_review(root);calls=[]
    def compare(*args):
        calls.append(args)
        return dict(upward_confirmed=True,technical_non_regression=True,editorial_issues=[],test_stub=True)
    monkeypatch.setattr(iteration_gate,'compare_revision',compare)
    state=flow.submit(root,result)
    assert state['stage']=='complete' and state['status']=='running' and state['pending'] is None
    state=flow.advance(root)
    assert state['status']=='complete' and state['output']==str(root/'rendered/one-minute-final.mp4')
    assert flow.advance(root)==state and len(calls)==1
    assert not (root/f'flow/revisions/{job["id"]}-gate').exists()


@pytest.mark.parametrize('flag',[None,False])
def test_original_workflow_without_enforced_gate_keeps_legacy_completion(tmp_path,monkeypatch,flag):
    root=tmp_path/'legacy';job,result=pending_review(root,flag=flag)
    (root/'revision.json').unlink()
    def forbidden(*args):raise AssertionError('Legacy review must not call revision comparison')
    monkeypatch.setattr(iteration_gate,'compare_revision',forbidden)
    flow.submit(root,result);state=flow.advance(root)
    assert state['status']=='complete'
    assert not (root/'research/iteration-gate.json').exists()


def test_gate_cannot_override_stale_technical_qa(tmp_path,monkeypatch):
    root=tmp_path/'current';job,result=pending_review(root)
    before=flow.read(root/'flow/state.json')
    write_json(root/'rendered/qa.json',dict(passed=True,sha256='old-output'))
    def forbidden(*args):raise AssertionError('QA failure must precede comparison')
    monkeypatch.setattr(iteration_gate,'compare_revision',forbidden)
    with pytest.raises(ValueError,match='Technical QA'):flow.submit(root,result)
    assert flow.read(root/'flow/state.json')==before
    assert not (root/f'flow/jobs/{job["id"]}-result.json').exists()


def test_explicit_host_rejection_never_calls_success_gate(tmp_path,monkeypatch):
    root=tmp_path/'current';job,result=pending_review(root)
    result['review'].update(verdict='revise',issues=[dict(stage='editorial',message='Complete statement is cut off')])
    def forbidden(*args):raise AssertionError('Rejected review must route straight to repair')
    monkeypatch.setattr(iteration_gate,'compare_revision',forbidden)
    state=flow.submit(root,result)
    assert state['stage']=='repair' and state['repair_issues'][0]['message']=='Complete statement is cut off'
    assert (root/f'flow/revisions/{job["id"]}/one-minute-final.mp4').is_file()


def test_missing_timeline_comparison_error_still_archives_available_film_and_requests_repair(tmp_path,monkeypatch):
    root=tmp_path/'current';job,result=pending_review(root)
    (root/'rendered/timeline.json').unlink()
    def read_required_timeline(parent,current,objectives):
        # Exercise a real filesystem failure from inside comparison, without
        # declaring the byte fixture decoded or aesthetically improved.
        return flow.read(current/'rendered/timeline.json')
    monkeypatch.setattr(iteration_gate,'compare_revision',read_required_timeline)
    state=flow.submit(root,result)
    assert state['stage']=='repair' and state['status']=='running'
    assert 'FileNotFoundError' in state['repair_issues'][0]['message']
    assert 'timeline.json' in state['repair_issues'][0]['message']
    archive=root/f'flow/revisions/{job["id"]}-gate'
    assert digest(archive/'one-minute-final.mp4')==result['review']['sha256']
    assert (archive/'qa.json').exists() and not (archive/'timeline.json').exists()
    assert flow.read(archive/'iteration-gate.json')['upward_confirmed'] is False
    assert flow.advance(root)['pending']['kind']=='repair'


def test_missing_revision_metadata_cannot_complete_or_leave_review_pending(tmp_path,monkeypatch):
    root=tmp_path/'current';job,result=pending_review(root)
    (root/'revision.json').unlink()
    def forbidden(*args):raise AssertionError('Missing parent binding must fail before comparison')
    monkeypatch.setattr(iteration_gate,'compare_revision',forbidden)
    state=flow.submit(root,result)
    assert state['stage']=='repair' and state['pending'] is None and state['status']=='running'
    assert 'revision.json' in state['repair_issues'][0]['message'] and 'FileNotFoundError' in state['repair_issues'][0]['message']
    archive=root/f'flow/revisions/{job["id"]}-gate'
    assert digest(archive/'one-minute-final.mp4')==result['review']['sha256']
    assert flow.read(root/'research/iteration-gate.json')['upward_confirmed'] is False
    assert flow.advance(root)['pending']['kind']=='repair'


def attribution_inputs(root,result):
    write_json(root/'brief.json',dict(beats=[dict(text='Current narration fixture')]))
    write_json(root/'research/evidence.json',dict(sources=[dict(id='source',url='https://example.org/source',
        author='Creator',title='Original context',kind='community',summary='Controller fixture only',
        retrieved_at='2026-11-13',tool_reference='test-worker',original_page_read=True)]))
    write_json(root/'research/attribution-check.json',dict(checks=1,semantic_fact_verification=False))
    result['artifacts']+=['brief.json','research/evidence.json','research/attribution-check.json']


def test_attribution_review_flag_is_required_before_any_completion_or_gate(tmp_path,monkeypatch):
    root=tmp_path/'current';job,result=pending_review(root);attribution_inputs(root,result)
    before=flow.read(root/'flow/state.json')
    def forbidden(*args,**kwargs):raise AssertionError('Missing host attribution review must fail before validator and gate')
    monkeypatch.setattr(claim_attribution,'validate_attribution',forbidden)
    monkeypatch.setattr(iteration_gate,'compare_revision',forbidden)
    with pytest.raises(ValueError,match='Original-context attribution review is required'):
        flow.submit(root,result)
    assert flow.read(root/'flow/state.json')==before
    assert not (root/f'flow/jobs/{job["id"]}-result.json').exists()


@pytest.mark.parametrize('missing',['brief.json','research/evidence.json','research/attribution-check.json'])
def test_attribution_review_requires_every_current_artifact_binding(tmp_path,monkeypatch,missing):
    root=tmp_path/'current';job,result=pending_review(root);attribution_inputs(root,result)
    result['review']['attribution_review']=True;result['artifacts'].remove(missing)
    before=flow.read(root/'flow/state.json');validated=[]
    def validate(current,brief,evidence):
        validated.append((current,brief,evidence));return dict(checks=1,semantic_fact_verification=False)
    def forbidden(*args):raise AssertionError('Incomplete input binding must fail before iteration gate')
    monkeypatch.setattr(claim_attribution,'validate_attribution',validate)
    monkeypatch.setattr(iteration_gate,'compare_revision',forbidden)
    with pytest.raises(ValueError,match='bind current brief and source evidence'):
        flow.submit(root,result)
    assert validated and validated[0][1]==flow.read(root/'brief.json')
    assert flow.read(root/'flow/state.json')==before
    assert not (root/f'flow/jobs/{job["id"]}-result.json').exists()


def test_current_attribution_review_is_revalidated_and_hash_bound_before_iteration_gate(tmp_path,monkeypatch):
    root=tmp_path/'current';job,result=pending_review(root);attribution_inputs(root,result)
    result['review']['attribution_review']=True;calls=[]
    current_brief=dict(beats=[dict(text='Current revised narration, not cached review text')])
    write_json(root/'brief.json',current_brief)
    def validate(current,brief,evidence):
        assert current==root and brief==current_brief
        assert evidence['source']['url']=='https://example.org/source'
        calls.append('validate-current-attribution')
        return dict(checks=1,semantic_fact_verification=False)
    def compare(*args):
        assert calls==['validate-current-attribution']
        saved=flow.read(root/f'flow/jobs/{job["id"]}-result.json')
        for name in ('brief.json','research/evidence.json','research/attribution-check.json'):
            assert saved['artifact_sha256'][name]==digest(root/name)
        calls.append('compare-after-binding')
        return dict(upward_confirmed=True,editorial_issues=[],test_stub=True)
    monkeypatch.setattr(claim_attribution,'validate_attribution',validate)
    monkeypatch.setattr(iteration_gate,'compare_revision',compare)
    state=flow.submit(root,result)
    assert calls==['validate-current-attribution','compare-after-binding']
    assert state['stage']=='complete' and state['pending'] is None
    assert flow.advance(root)['status']=='complete'
