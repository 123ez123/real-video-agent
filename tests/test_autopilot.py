import json
from pathlib import Path
import wave

import pytest

from real_video_agent import autopilot as flow
from real_video_agent.download_support import digest, write_json
from real_video_agent.minute_pipeline import validate_ranges, source_video_filter


def begin(root):
    return flow.start(root,'a fresh model','2026-11-12',free_online=True)


def test_evidence_first_budget_uses_voice_duration_after_initial_research(tmp_path):
    config=dict(target_duration_seconds=480,acquisition_strategy='evidence_first')
    assert flow.inventory_requirement(tmp_path,config)==72
    (tmp_path/'voice').mkdir()
    write_json(tmp_path/'voice/timing.json',dict(total_duration_seconds=450,chapter_title_seconds=9))
    assert flow.inventory_requirement(tmp_path,config)==pytest.approx(441*1.2)
    write_json(tmp_path/'voice/timing.json',dict(retiming=dict(total_duration_seconds=217.3)))
    assert flow.inventory_requirement(tmp_path,dict(acquisition_strategy='evidence_first'))==pytest.approx(217.3*1.2)
    assert flow.inventory_requirement(tmp_path,dict(target_duration_seconds=480))==576


def result(root,job,**kwargs):
    (root/'evidence.txt').write_text('actual worker artifact',encoding='utf-8')
    return dict(job_id=job['id'],status='done',worker='active_agent',summary='Source review completed',artifacts=['evidence.txt'],**kwargs)


def stage(root,name):
    s=flow.read(root/'flow/state.json');s.update(stage=name,pending=None,status='running')
    write_json(root/'flow/state.json',s)
    return s


def test_pending_job_is_stable_and_submission_hashes_artifacts(tmp_path):
    s=begin(tmp_path);assert s['pending']['kind']=='research'
    assert flow.advance(tmp_path)==s
    s=flow.submit(tmp_path,result(tmp_path,s['pending']))
    assert s['stage']=='select' and s['pending'] is None
    saved=flow.read(tmp_path/'flow/jobs/000-result.json')
    assert saved['artifact_sha256']['evidence.txt']==digest(tmp_path/'evidence.txt')
    with pytest.raises(ValueError,match='Stale'):flow.submit(tmp_path,saved)


def test_promoted_audio_visual_inspection_skips_compile(tmp_path):
    begin(tmp_path)
    config=flow.read(tmp_path/'episode.json');config['audio_promoted']=True
    write_json(tmp_path/'episode.json',config)
    s=stage(tmp_path,'match')
    job=flow.request(tmp_path,s,'inspect',{'assets':[]})['pending']
    result_value=result(tmp_path,job)
    state=flow.submit(tmp_path,result_value)
    assert state['stage']=='match'


def test_artifacts_cannot_escape_project(tmp_path):
    begin(tmp_path)
    with pytest.raises(ValueError,match='outside project'):flow.checked_artifacts(tmp_path,['../private.txt'])


def test_shortage_runs_discovery_and_requests_new_sources(tmp_path,monkeypatch):
    begin(tmp_path);stage(tmp_path,'acquire')
    write_json(tmp_path/'research/selection.json',{'selected':{'search_query':'new topic'}})
    monkeypatch.setattr(flow.episode,'acquire',lambda r:{'new_candidates':2})
    monkeypatch.setattr(flow,'inventory',lambda r:[{'duration_seconds':10},{'duration_seconds':20}])
    calls=[]
    monkeypatch.setattr(flow.episode,'discover',lambda r,q,limit:(calls.append(q) or {'status':'ok','results':[]}))
    s=flow.advance(tmp_path)
    assert calls==['new topic real test comparison demo']
    assert s['pending']['kind']=='supplement'
    assert s['pending']['payload']['reason']['usable_seconds_upper_bound']==30


def test_missing_reviewed_clip_runs_targeted_discovery(tmp_path, monkeypatch):
    begin(tmp_path)
    stage(tmp_path, 'match')
    write_json(tmp_path/'research/selection.json', {'selected': {'search_query': 'repair'}})
    missing={'asset':'cover', 'scene_ids':['lift'], 'source_ids':['original'], 'query':'Framework input cover lift'}

    def match_with_missing_file(_):
        raise flow.episode.UnavailableVisualAsset([missing])

    monkeypatch.setattr(flow.episode, 'match', match_with_missing_file)
    monkeypatch.setattr(flow.episode, 'discover', lambda root, query, limit: {'status':'ok','query':query})
    state=flow.advance(tmp_path)
    job=state['pending']
    assert job['kind']=='supplement'
    assert job['payload']['video_discovery']['query']==missing['query']
    assert flow.read(tmp_path/'research/gaps.json')['gaps']==[missing]


@pytest.mark.parametrize(('target','usable','expected_required','shortage'),[
    (180,215,216,True),
    (180,216,216,False),
    (60,72,72,False),
])
def test_acquisition_coverage_scales_with_explicit_target(tmp_path,monkeypatch,target,usable,expected_required,shortage):
    begin(tmp_path);stage(tmp_path,'acquire')
    write_json(tmp_path/'research/selection.json',{'selected':{'search_query':'new topic'}})
    write_json(tmp_path/'episode.json',dict(keywords='new topic',target_duration_seconds=target,max_source_seconds=24))
    monkeypatch.setattr(flow.episode,'acquire',lambda r:{'new_candidates':3})
    rows=[dict(source_id=f's{i}',sha256=f'{i:064x}',record=f'{i}.json',duration_seconds=24) for i in range(usable//24)]
    if usable%24:rows.append(dict(source_id='tail',sha256='f'*64,record='tail.json',duration_seconds=usable%24))
    monkeypatch.setattr(flow,'inventory',lambda r:rows)
    monkeypatch.setattr(flow,'inspect_packet',lambda r,assets:{'assets':assets})
    monkeypatch.setattr(flow.episode,'discover',lambda r,q,limit:{'status':'ok','results':[]})
    s=flow.advance(tmp_path)
    assert s['history'][-2]['required_usable_seconds']==expected_required
    if shortage:
        assert s['pending']['kind']=='supplement'
        assert s['pending']['payload']['reason']['required']==expected_required
    else:
        assert s['pending']['kind']=='inspect'


def test_inventory_counts_only_unique_verified_media_sha(tmp_path):
    (tmp_path/'research').mkdir()
    media=tmp_path/'clip.mp4';media.write_bytes(b'verified clip fixture')
    sha=digest(media)
    write_json(tmp_path/'episode.json',{})
    write_json(tmp_path/'research/evidence.json',{'sources':[
        dict(id='s1',url='https://example.org/1',author='a',title='1',kind='primary',summary='x',retrieved_at='today',tool_reference='x',original_page_read=True,video_url='https://video.example/1'),
        dict(id='s2',url='https://example.org/2',author='b',title='2',kind='primary',summary='x',retrieved_at='today',tool_reference='x',original_page_read=True,video_url='https://video.example/2')
    ]})
    write_json(tmp_path/'research/selection.json',{'selected':{'source_ids':['s1','s2']}})
    for i,url in enumerate(('https://video.example/1','https://video.example/2')):
        folder=tmp_path/f'download-{i}';folder.mkdir()
        write_json(folder/'attempt.json',dict(status='downloaded_and_decode_verified',requested_url=url,file=str(media),sha256=sha,duration_seconds=80))
    rows=flow.inventory(tmp_path)
    assert len(rows)==1 and rows[0]['sha256']==sha


def test_retry_exhaustion_never_marks_complete(tmp_path):
    s=begin(tmp_path);s['max_rounds']=1
    s=flow.request(tmp_path,s,'research',{'validation_error':'still missing evidence'})
    assert s['status']=='needs_attention' and s['stage']=='stopped'


def review_job(root):
    s=begin(root);s=stage(root,'render')
    (root/'rendered').mkdir();(root/'rendered/one-minute-final.mp4').write_bytes(b'test-only media fixture')
    sha=digest(root/'rendered/one-minute-final.mp4')
    write_json(root/'rendered/qa.json',dict(passed=True,sha256=sha))
    return flow.request(root,s,'review',{'sha256':sha})['pending'],sha


def test_review_rejection_archives_and_routes_to_repair(tmp_path):
    job,sha=review_job(tmp_path)
    flow.submit(tmp_path,result(tmp_path,job,review=dict(sha256=sha,verdict='revise',issues=[{'stage':'layout','message':'source label clipped'}])))
    s=flow.advance(tmp_path)
    assert s['pending']['kind']=='repair'
    assert s['pending']['payload']['issues'][0]['message']=='source label clipped'
    assert digest(tmp_path/f'flow/revisions/{job["id"]}/one-minute-final.mp4')==sha


def test_promoted_audio_visual_repair_resumes_matching(tmp_path):
    job, sha = review_job(tmp_path)
    config = flow.read(tmp_path/'episode.json')
    config['audio_promoted'] = True
    write_json(tmp_path/'episode.json', config)
    flow.submit(tmp_path, result(tmp_path, job, review=dict(
        sha256=sha, verdict='revise', issues=[dict(stage='layout', message='Remove overlapping headline')],
    )))
    repair = flow.advance(tmp_path)['pending']
    assert repair['kind'] == 'repair'
    assert flow.submit(tmp_path, result(tmp_path, repair))['stage'] == 'match'


def test_review_cannot_pass_stale_qa(tmp_path):
    job,sha=review_job(tmp_path)
    write_json(tmp_path/'rendered/qa.json',dict(passed=True,sha256='old film'))
    review=dict(sha256=sha,verdict='pass',claim_visual_match=True,source_labels=True,screenshots_readable=True,narrative_complete=True,no_padding=True)
    with pytest.raises(ValueError,match='current output'):flow.submit(tmp_path,result(tmp_path,job,review=review))
    assert flow.read(tmp_path/'flow/state.json')['pending']['id']==job['id']


def test_approved_completion_is_idempotent(tmp_path):
    job,sha=review_job(tmp_path)
    review=dict(sha256=sha,verdict='pass',claim_visual_match=True,source_labels=True,screenshots_readable=True,narrative_complete=True,no_padding=True)
    flow.submit(tmp_path,result(tmp_path,job,review=review));s=flow.advance(tmp_path)
    assert s['status']=='complete' and flow.advance(tmp_path)==s


def test_compile_rejection_returns_actual_reason(tmp_path,monkeypatch):
    begin(tmp_path);stage(tmp_path,'compile')
    def invalid(_):raise ValueError('Original post screenshot must accompany its own test footage')
    monkeypatch.setattr(flow.episode,'compile_brief',invalid)
    s=flow.advance(tmp_path)
    assert s['pending']['kind']=='repair'
    assert 'Original post' in s['pending']['payload']['issues'][0]['message']


@pytest.mark.parametrize(('category','retryable'),[('rate_limit',True),('credentials',False),('alignment',False)])
def test_fish_failure_is_preserved_as_repair_without_paid_fallback(tmp_path,monkeypatch,category,retryable):
    from real_video_agent.fish_voice import FishVoiceError
    begin(tmp_path);stage(tmp_path,'compile')
    monkeypatch.setattr(flow.episode,'compile_brief',lambda r:None)
    async def failure(*args,**kwargs):
        raise FishVoiceError(category,'sanitized failure',retryable=retryable)
    monkeypatch.setattr(flow,'prepare',failure)
    monkeypatch.setattr(flow.episode,'match',lambda r:pytest.fail('Cannot match failed speech'))
    monkeypatch.setattr(flow,'render',lambda r:pytest.fail('Cannot render failed speech'))
    state=flow.advance(tmp_path)
    assert state['pending']['kind']=='repair'
    issue=state['pending']['payload']['issues'][0]
    assert issue['category']==category and issue['retryable']==retryable
    assert flow.read(tmp_path/'research/voice-failure.json')==issue


def test_document_keeps_source_hash_and_reading_budget(tmp_path):
    p=tmp_path/'screen.png';p.write_bytes(b'screenshot fixture')
    shot=dict(kind='document',duration=5,community_capture=dict(path=str(p),sha256=digest(p)))
    assert validate_ranges([shot],{})=={}
    with pytest.raises(ValueError,match='Too much'):validate_ranges([shot,shot,shot],{})
    p.write_bytes(b'changed')
    with pytest.raises(ValueError,match='changed'):validate_ranges([shot],{})


def test_new_clause_prefers_unseen_scene_not_adjacent_seconds(tmp_path):
    (tmp_path/'research').mkdir();(tmp_path/'voice').mkdir()
    (tmp_path/'media').write_bytes(b'fixture');(tmp_path/'frame').write_bytes(b'fixture')
    sha=digest(tmp_path/'media')
    write_json(tmp_path/'attempt.json',dict(status='downloaded_and_decode_verified',file=str(tmp_path/'media'),sha256=sha,duration_seconds=80))
    write_json(tmp_path/'episode.json',dict(max_shot_seconds=2.2,max_source_seconds=80))
    write_json(tmp_path/'brief.json',dict(label='test',beats=[dict(tags=['campus'],source_ids=['s'],visual_source_ids=['s'],headline='test',phase='test') for _ in range(6)]))
    write_json(tmp_path/'voice/timing.json',dict(clauses=[dict(start=.35 if i==0 else i*10+.045) for i in range(6)]))
    write_json(tmp_path/'research/evidence.json',dict(sources=[dict(id='s',url='https://example.org/s',author='s',title='test',kind='primary',summary='fixture',retrieved_at='today',tool_reference='fixture',original_page_read=True)]))
    scenes=[dict(id=str(i),asset='s',source_id='s',source_sha256=sha,start=i*20,end=(i+1)*20,tags=['campus'],review_note='fixture',frame_evidence=['frame'],credit='test') for i in range(4)]
    write_json(tmp_path/'shot-bank.json',dict(assets={'s':'attempt.json'},scenes=scenes))
    flow.episode.match(tmp_path)
    sections=flow.read(tmp_path/'edit-plan.json')['sections']
    assert len({s['scene_id'] for s in sections[0]['shots']})==1
    assert sections[0]['shots'][0]['scene_id']!=sections[1]['shots'][0]['scene_id']


def test_supplement_searches_the_actual_missing_action(tmp_path,monkeypatch):
    s=begin(tmp_path)
    write_json(tmp_path/'research/selection.json',{'selected':{'search_query':'broad topic'}})
    calls=[]
    monkeypatch.setattr(flow.episode,'discover',lambda r,q,limit:(calls.append(q) or {'status':'ok'}))
    reason={'gaps':[{'query':'model failure stop condition video'},{'query':'model restart test'}]}
    s=flow.replenish(tmp_path,s,reason)
    assert calls==['model failure stop condition video']
    assert s['pending']['payload']['remaining_gap_queries']==['model restart test']


def test_comparison_crop_cannot_remove_identity_or_escape_source():
    panels=[dict(label='A original upper',crop=[.2,.05,.6,.4]),dict(label='B original lower',crop=[.2,.55,.6,.4])]
    assert 'hstack=inputs=2' in source_video_filter(dict(comparison_panels=panels))
    panels[0]['crop']=[.5,.05,.6,.4]
    with pytest.raises(ValueError,match='outside source'):source_video_filter(dict(comparison_panels=panels))
    panels[0]['crop']=[.2,.05,.6,.4];panels[0]['label']=''
    with pytest.raises(ValueError,match='identity'):source_video_filter(dict(comparison_panels=panels))


def approved_visual_fixture(root):
    """Offline valid WAV and explicit protocol approval, not actual listening evidence."""
    from real_video_agent.editorial_gates import audio_packet
    flow.start(root, 'Visual recovery fixture', '2026-11-15', free_online=True, model_review=False)
    config = flow.read(root/'episode.json')
    config.update(require_audio_review=True, timing_mode='natural', voice_provider='fish',
                  fish_voice_id='a'*32, voice_profile='expressive_natural', max_duration_seconds=90,
                  acquisition_strategy='evidence_first')
    write_json(root/'episode.json', config)
    source = dict(id='source', url='https://example.org/fixture', author='Fixture', title='Fixture source',
                  kind='primary', summary='Protocol only', retrieved_at='2026-11-15',
                  tool_reference='synthetic fixture', original_page_read=True)
    write_json(root/'research/evidence.json', {'sources':[source]})
    write_json(root/'research/selection.json', {'selected':{'id':'fixture','source_ids':['source']}})
    write_json(root/'brief.json', dict(topic_id='fixture', title='Fixture', editorial_note='Protocol fixture',
        beats=[dict(text=f'Offline test clause {i}.', tags=['fixture'], source_ids=['source']) for i in range(8)]))
    flow.episode.compile_brief(root)
    (root/'voice').mkdir()
    with wave.open(str(root/'voice/narration.wav'), 'wb') as stream:
        stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\0\0'*8000)
    write_json(root/'voice/timing.json', dict(sha256=digest(root/'voice/narration.wav'), total_duration_seconds=1))
    write_json(root/'research/audio-review.json', dict(sha256=audio_packet(root)['sha256'],
        reviewer='synthetic protocol fixture', verdict='pass', issues=[], listening_method='user_acceptance',
        user_acceptance=True, approval_note='Fixture only; no real listening claim'))
    return config


def test_post_audio_supplement_revalidates_visuals_without_tts_or_reapproval(tmp_path, monkeypatch):
    from real_video_agent.editorial_gates import AUDIO_INPUTS, require_audio_approval
    approved_visual_fixture(tmp_path)
    before = {name:digest(tmp_path/name) for name in AUDIO_INPUTS}
    approved = require_audio_approval(tmp_path)['sha256']
    state = stage(tmp_path, 'match')
    job = flow.request(tmp_path, state, 'supplement', {'reason':{'kind':'required_visual_not_shown'}})['pending']
    flow.submit(tmp_path, result(tmp_path, job))
    calls = []
    monkeypatch.setattr(flow.episode, 'select', lambda root: calls.append('select'))
    monkeypatch.setattr(flow.episode, 'acquire', lambda root: calls.append('acquire') or {})
    monkeypatch.setattr(flow, 'inventory', lambda root: [{'duration_seconds':24}]*3)
    monkeypatch.setattr(flow, 'inspect_packet', lambda root, rows: {'contract':'Inspect actual new windows'})
    inspection = flow.advance(tmp_path)['pending']
    assert inspection['kind'] == 'inspect' and calls == ['select','acquire']
    brief = flow.read(tmp_path/'brief.json')
    brief['beats'][4]['reviewed_visual_sequence'] = [{'kind':'video','duration_frames':30,'scene_id':'fixture'}]
    brief['title'] = 'Updated visual title'
    write_json(tmp_path/'brief.json', brief)
    config = flow.read(tmp_path/'episode.json'); config.pop('target_duration_seconds', None)
    config['intro_overlay'] = {'visual_only':True}; write_json(tmp_path/'episode.json', config)
    assert flow.submit(tmp_path, result(tmp_path, inspection))['stage'] == 'compile'
    compile_brief = flow.episode.compile_brief
    def checked_compile(root):
        calls.append('compile'); return compile_brief(root)
    monkeypatch.setattr(flow.episode, 'compile_brief', checked_compile)
    async def forbidden_voice(*args, **kwargs): pytest.fail('Approved voice must not be regenerated for visuals')
    monkeypatch.setattr(flow, 'prepare', forbidden_voice)
    monkeypatch.setattr(flow.episode, 'match', lambda root: calls.append('match'))
    class ReachedRender(Exception): pass
    monkeypatch.setattr(flow, 'render', lambda root: (_ for _ in ()).throw(ReachedRender()))
    with pytest.raises(ReachedRender): flow.advance(tmp_path)
    assert calls == ['select','acquire','compile','match']
    assert {name:digest(tmp_path/name) for name in AUDIO_INPUTS} == before
    assert require_audio_approval(tmp_path)['sha256'] == approved
    state = flow.read(tmp_path/'flow/state.json')
    assert state['pending'] is None and state['stage'] == 'render'
    assert any(event['event']=='approved_audio_reused_after_visual_compile' for event in state['history'])


@pytest.mark.parametrize('change', ['text', 'delivery', 'voice', 'pause', 'stale_approval'])
def test_audible_change_or_stale_approval_keeps_regular_voice_path(tmp_path, monkeypatch, change):
    approved_visual_fixture(tmp_path); stage(tmp_path, 'compile')
    brief = flow.read(tmp_path/'brief.json'); config = flow.read(tmp_path/'episode.json')
    if change == 'text': brief['beats'][0]['text'] += 'New audible words.'
    elif change == 'delivery': brief['beats'][0]['delivery'] = 'turn'
    elif change == 'voice': config['fish_voice_id'] = 'b'*32
    elif change == 'pause': brief['beats'][0]['original_after'] = {'duration':3}
    else:
        review = flow.read(tmp_path/'research/audio-review.json'); review['sha256'] = 'stale'
        write_json(tmp_path/'research/audio-review.json', review)
    write_json(tmp_path/'brief.json', brief); write_json(tmp_path/'episode.json', config)
    class ReachedVoice(Exception): pass
    async def stop_before_voice(*args, **kwargs): raise ReachedVoice()
    monkeypatch.setattr(flow, 'prepare', stop_before_voice)
    monkeypatch.setattr(flow.episode, 'match', lambda root: pytest.fail('Changed audio cannot bypass synthesis/listening'))
    with pytest.raises(ReachedVoice): flow.advance(tmp_path)


def test_visual_audio_reuse_does_not_bypass_source_validation(tmp_path, monkeypatch):
    approved_visual_fixture(tmp_path); stage(tmp_path, 'compile')
    brief = flow.read(tmp_path/'brief.json'); brief['beats'][0]['source_ids'] = ['invented']
    write_json(tmp_path/'brief.json', brief)
    monkeypatch.setattr(flow, 'prepare', lambda *args, **kwargs: pytest.fail('Invalid evidence must stop before voice'))
    state = flow.advance(tmp_path)
    assert state['pending']['kind'] == 'repair'
    assert 'Unknown evidence' in state['pending']['payload']['issues'][0]['message']
