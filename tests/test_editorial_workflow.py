"""Host protocol tests; byte fixtures are not real video or listening approval."""
from copy import deepcopy

import pytest

from real_video_agent import autopilot, editorial_workflow as workflow
from real_video_agent.download_support import digest, write_json


def snapshot(root):
    return {str(p.relative_to(root)):digest(p) for p in root.rglob('*') if p.is_file()}


def parent(root):
    for name in ['flow','rendered','research','media','voice']:(root/name).mkdir(parents=True,exist_ok=True)
    film=root/'rendered/one-minute-final.mp4';film.write_bytes(b'completed parent fixture; not codec evidence')
    source=root/'media/source.mp4';source.write_bytes(b'verified source fixture')
    (root/'research/frame.jpg').write_bytes(b'reviewed frame fixture')
    write_json(root/'flow/state.json',dict(status='complete',pending=None,output=str(film)))
    write_json(root/'rendered/qa.json',dict(passed=True,sha256=digest(film)))
    write_json(root/'episode.json',dict(keywords='A distinct keyword',timing_mode='natural',max_duration_seconds=120,
                                      continuity_edit=True,evidence_design='clear'))
    write_json(root/'brief.json',dict(topic_id='test',beats=[]))
    write_json(root/'media/attempt.json',dict(status='downloaded_and_decode_verified',decode=dict(status='passed'),
               file=str(source),sha256=digest(source),route='yt-dlp'))
    write_json(root/'shot-bank.json',dict(assets={'a':'media/attempt.json'},scenes=[
        dict(asset='a',source_sha256=digest(source),frame_evidence=['research/frame.jpg'])]))
    write_json(root/'research/evidence.json',dict(sources=[]))
    return root


def completed_job(job,artifact,summary='Worker supplied explicit source-bound artifacts'):
    return dict(job_id=job['id'],status='done',worker='active_agent',summary=summary,artifacts=[artifact])


def test_keyword_start_defaults_to_natural_clear_continuous_and_waits_for_real_host(tmp_path):
    root=tmp_path/'fresh'
    state=workflow.start(root,'  Fresh model X  ','2026-11-13',max_duration_seconds=91.5)
    config=autopilot.read(root/'episode.json')
    assert config['keywords']=='Fresh model X'
    assert config['timing_mode']=='natural' and config['max_duration_seconds']==91.5
    assert config['continuity_edit'] is True and config['evidence_design']=='clear'
    assert config['voice_provider']=='elevenlabs'
    assert config['elevenlabs_model']=='eleven_v4'
    assert config['elevenlabs_voice_id']=='13SIKAkwMEHYXyDYdGRl'
    assert config['elevenlabs_tempo']==1.2
    assert config['voice_profile']=='expressive_natural'
    assert not {'voice','rate','pitch','gap_seconds'} & set(config)
    assert state['status']=='awaiting_agent_tools' and state['pending']['kind']=='research'
    assert state['free_online'] is False and config['published'] is False
    assert 'Fresh model X'==state['pending']['keywords']
    assert autopilot.advance(root)==state
    assert not (root/'brief.json').exists() and not (root/'rendered').exists()
    write_json(root/'research/host-evidence.json',dict(note='Explicit test worker artifact'))
    result=completed_job(state['pending'],'research/host-evidence.json')
    submitted=autopilot.submit(root,result)
    assert submitted['stage']=='select' and submitted['pending'] is None and submitted['status']=='running'
    saved=autopilot.read(root/'flow/jobs/000-result.json')
    assert saved['artifact_sha256']['research/host-evidence.json']==digest(root/'research/host-evidence.json')
    with pytest.raises(ValueError,match='Stale'):autopilot.submit(root,result)


@pytest.mark.parametrize('change,error',[
    ({'keywords':''},'Keywords'),({'keywords':None},'Keywords'),({'keywords':123},'Keywords'),
    ({'as_of_date':None},'ISO date'),({'as_of_date':'2026-02-30'},'ISO date'),
    ({'as_of_date':'20261113'},'ISO date'),({'as_of_date':'tomorrow'},'ISO date'),
    ({'max_duration_seconds':4.9},'duration cap'),({'max_duration_seconds':481},'duration cap'),
    ({'max_duration_seconds':True},'duration cap'),({'max_duration_seconds':float('nan')},'duration cap'),
    ({'max_duration_seconds':'60'},'duration cap'),({'free_online':'yes'},'boolean'),
    ({'model_review':1},'boolean'),
])
def test_invalid_start_has_no_partial_project(tmp_path,change,error):
    root=tmp_path/'new';kwargs=dict(keywords='A new keyword',as_of_date='2026-11-13')
    kwargs.update(change)
    with pytest.raises(ValueError,match=error):workflow.start(root,**kwargs)
    assert not root.exists()


def test_invalid_current_voice_selection_has_no_partial_project(tmp_path,monkeypatch):
    root=tmp_path/'new'
    def invalid_selection():
        raise ValueError('Current selected narrator configuration is invalid')
    monkeypatch.setattr(workflow,'selected_voice_config',invalid_selection)
    with pytest.raises(ValueError,match='selected narrator'):
        workflow.start(root,'A new keyword','2026-11-13')
    assert not root.exists()


def test_general_topic_still_validates_date_before_creating_empty_workspace(tmp_path):
    root=tmp_path/'new';root.mkdir()
    with pytest.raises(ValueError,match='ISO date'):
        workflow.start(root,'Blender filmmaking','invalid',model_review=False)
    assert list(root.iterdir())==[]
    state=workflow.start(root,'Blender filmmaking','2026-11-13',model_review=False)
    assert state['pending']['kind']=='research'
    assert 'review_type' not in autopilot.read(root/'episode.json')


def test_existing_files_and_file_parent_are_rejected_without_overwrite(tmp_path):
    root=tmp_path/'existing';root.mkdir();(root/'keep.txt').write_text('unchanged')
    before=snapshot(root)
    with pytest.raises(ValueError,match='already contains'):workflow.start(root,'new','2026-11-13')
    assert snapshot(root)==before
    file=tmp_path/'file';file.write_text('unchanged')
    with pytest.raises(ValueError,match='parent must be a directory'):
        workflow.start(file/'child','new','2026-11-13')
    assert file.read_text()=='unchanged'


@pytest.mark.parametrize('bad',[None,'',False,23])
def test_invalid_project_path_has_clear_input_error(bad):
    with pytest.raises(ValueError,match='Project path'):
        workflow.start(bad,'new','2026-11-13')


def test_natural_inspection_submission_requests_duration_aware_fresh_draft(tmp_path):
    root=tmp_path/'fresh';state=workflow.start(root,'New topic','2026-11-13',max_duration_seconds=95)
    # Enter the actual inspect host protocol without networking or pretending to
    # download video. The controller must route the submitted bank to draft.
    state.update(stage='inspect',pending=None,status='running')
    job=autopilot.request(root,state,'inspect',{'contract':'Test host protocol fixture'})['pending']
    write_json(root/'shot-bank.json',dict(assets={},scenes=[]))
    submitted=autopilot.submit(root,completed_job(job,'shot-bank.json'))
    assert submitted['stage']=='draft'
    state=autopilot.advance(root)
    assert state['pending']['kind']=='draft'
    contract=state['pending']['payload']['contract']
    for phrase in ['95 seconds','tempo ratio 1.0','editorial purpose','before it','after it',
                   'complete statement','speaker identity','start/end boundaries','request more research']:
        assert phrase in contract
    assert '56-60.358' not in contract
    write_json(root/'brief.json',dict(title='A new independent draft',beats=[]))
    submitted=autopilot.submit(root,completed_job(state['pending'],'brief.json'))
    assert submitted['stage']=='compile' and submitted['status']=='running'
    assert not (root/'rendered').exists()


def test_eight_minute_draft_contract_requires_cases_and_rhythm_without_a_filler_quota(tmp_path):
    root=tmp_path/'fresh';state=workflow.start(root,'New topic','2026-11-13',
                                                max_duration_seconds=480,
                                                target_duration_seconds=480)
    state.update(stage='draft',pending=None,status='running')
    write_json(root/'flow/state.json',state)
    result=autopilot.advance(root)
    contract=result['pending']['payload']['contract']
    assert 'up to 90' in contract
    assert 'do not fill a word or beat quota' in contract
    assert 'chapter_pacing' in contract and 'case_progression' in contract
    assert '3-8 chapters' in contract
    assert '480 seconds' in contract


def test_fixed60_draft_retains_legacy_duration_contract(tmp_path):
    root=tmp_path/'legacy';state=autopilot.start(root,'Old fixed configuration','2026-11-13')
    state.update(stage='draft',pending=None,status='running');write_json(root/'flow/state.json',state)
    result=autopilot.advance(root)
    assert '56-60.358 seconds' in result['pending']['payload']['contract']
    assert 'more than 3%' in result['pending']['payload']['contract']


def test_revision_forks_verified_inputs_and_requires_host_repair_submission(tmp_path):
    source=parent(tmp_path/'parent');before=snapshot(source);root=tmp_path/'next'
    objectives=['Give the key action a complete original-sound window','Improve the bridge back to analysis']
    state=workflow.revise(source,root,round_number=4,objectives=objectives,as_of_date='2026-11-13')
    assert snapshot(source)==before
    next_config=autopilot.read(root/'episode.json')
    assert next_config['voice_provider']=='elevenlabs'
    assert next_config['elevenlabs_model']=='eleven_v4'
    assert next_config['elevenlabs_voice_id']=='13SIKAkwMEHYXyDYdGRl'
    assert next_config['elevenlabs_tempo']==1.2
    assert next_config['voice_profile']=='expressive_natural'
    assert not {'voice','rate','pitch','gap_seconds'} & set(next_config)
    assert state['stage']=='repair' and state['status']=='awaiting_agent_tools'
    assert state['pending']['kind']=='repair' and state['pending']['keywords']=='A distinct keyword'
    assert [r['objective'] for r in state['pending']['payload']['issues']]==objectives
    assert autopilot.advance(root)==state
    revision=autopilot.read(root/'revision.json')
    assert revision['round']==4 and revision['parent_output_sha256']==digest(source/'rendered/one-minute-final.mp4')
    assert revision['download_performed'] is False
    assert not (root/'rendered').exists() and not (root/'voice/timing.json').exists()
    brief=autopilot.read(root/'brief.json');brief['editorial_note']='Actual revised input for the host protocol test'
    write_json(root/'brief.json',brief)
    submitted=autopilot.submit(root,completed_job(state['pending'],'brief.json'))
    assert submitted['stage']=='compile' and submitted['status']=='running' and 'output' not in submitted
    assert snapshot(source)==before


@pytest.mark.parametrize('change,error',[
    ({'round_number':None},'positive integer'),({'round_number':False},'positive integer'),
    ({'round_number':0},'positive integer'),({'objectives':None},'explicit nonempty'),
    ({'objectives':[]},'explicit nonempty'),({'objectives':[' ']},'explicit nonempty'),
    ({'objectives':'Improve'},'explicit nonempty'),({'as_of_date':'yesterday'},'ISO date'),
    ({'free_online':'yes'},'boolean'),
])
def test_invalid_revision_arguments_leave_no_partial_fork(tmp_path,change,error):
    source=parent(tmp_path/'parent');before=snapshot(source);root=tmp_path/'next'
    kwargs=dict(round_number=4,objectives=['Improve'],as_of_date='2026-11-13');kwargs.update(change)
    with pytest.raises(ValueError,match=error):workflow.revise(source,root,**kwargs)
    assert not root.exists() and snapshot(source)==before


@pytest.mark.parametrize('change,error',[
    ('keywords','nonempty keywords'),('public_json','Invalid or missing revision JSON'),
    ('hash','output hash'),('incomplete','must be complete'),
])
def test_invalid_parent_is_rejected_before_archive_directory_creation(tmp_path,change,error):
    source=parent(tmp_path/'parent');root=tmp_path/'next'
    if change=='keywords':write_json(source/'episode.json',dict(duration=60))
    elif change=='public_json':(source/'research/notes.json').write_text('{malformed')
    elif change=='hash':(source/'rendered/one-minute-final.mp4').write_bytes(b'changed after review')
    else:write_json(source/'flow/state.json',dict(status='awaiting_agent_tools',pending={}))
    before=snapshot(source)
    with pytest.raises(ValueError,match=error):
        workflow.revise(source,root,round_number=4,objectives=['Improve'],as_of_date='2026-11-13')
    assert not root.exists() and snapshot(source)==before


def test_private_extraction_json_is_neither_parsed_nor_inherited(tmp_path):
    source=parent(tmp_path/'parent');(source/'research/cookies.json').write_text('{not public evidence')
    root=tmp_path/'next'
    state=workflow.revise(source,root,round_number=4,objectives=['Improve'],as_of_date='2026-11-13')
    assert state['pending']['kind']=='repair' and not (root/'research/cookies.json').exists()


def test_incomplete_or_artifactless_host_submission_preserves_pending_revision(tmp_path):
    source=parent(tmp_path/'parent');root=tmp_path/'next'
    state=workflow.revise(source,root,round_number=4,objectives=['Improve'],as_of_date='2026-11-13')
    original=deepcopy(state);result=completed_job(state['pending'],'brief.json')
    result['status']='pending'
    with pytest.raises(ValueError,match='Incomplete'):autopilot.submit(root,result)
    result.update(status='done',artifacts=[])
    with pytest.raises(ValueError,match='concrete evidence'):autopilot.submit(root,result)
    assert autopilot.read(root/'flow/state.json')==original
