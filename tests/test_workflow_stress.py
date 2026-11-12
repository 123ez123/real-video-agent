"""Adversarial workflow checks. Local codecs are real; network responses are fixtures."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from real_video_agent import autopilot as flow
from real_video_agent.download_support import digest, media_identity_matches, write_json
from real_video_agent.minute_voice import retiming_plan
from real_video_agent.minute_pipeline import validate_ranges


SCRIPTS=Path(__file__).resolve().parents[1]/'skills/download-source-video/scripts'


def load_script(name):
    spec=importlib.util.spec_from_file_location('stress_'+name,SCRIPTS/(name+'.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def start_at(root,stage,max_rounds=2):
    state=flow.start(root,'new keyword stress fixture','2026-11-13',model_review=False,free_online=True,max_rounds=max_rounds)
    state.update(stage=stage,pending=None,status='running');write_json(root/'flow/state.json',state)
    return state


def worker_result(root,job,**extra):
    (root/'worker.txt').write_text('Offline worker evidence fixture',encoding='utf-8')
    return dict(job_id=job['id'],worker='active_agent',status='done',summary='Fixture job response',artifacts=['worker.txt'],**extra)


def test_voice_rejection_and_fake_repair_never_reach_render_or_complete(tmp_path,monkeypatch):
    start_at(tmp_path,'compile')
    monkeypatch.setattr(flow.episode,'compile_brief',lambda root:None)
    async def too_long(root,**kwargs):
        return retiming_plan({'voice_profile':'expressive_natural'},72)
    monkeypatch.setattr(flow,'prepare',too_long)
    rendered=[];monkeypatch.setattr(flow,'render',lambda root:rendered.append(root))
    for round_number in (1,2):
        state=flow.advance(tmp_path)
        assert state['pending']['kind']=='repair' and state['pending']['round']==round_number
        assert '72.000s' in state['pending']['payload']['issues'][0]['message']
        # A worker saying "fixed" without changing the problem cannot skip QA.
        flow.submit(tmp_path,worker_result(tmp_path,state['pending']))
    state=flow.advance(tmp_path)
    assert state['status']=='needs_attention' and state['stage']=='stopped'
    assert not rendered and not (tmp_path/'rendered/one-minute-final.mp4').exists()
    assert all(event['event']!='completed' for event in state['history'])


@pytest.mark.parametrize('motion', ['missing',False,None])
def test_motion_packet_cannot_be_approved_without_motion_review(tmp_path,motion):
    state=start_at(tmp_path,'render');out=tmp_path/'rendered';out.mkdir()
    (out/'one-minute-final.mp4').write_bytes(b'gate fixture, not codec evidence')
    sha=digest(out/'one-minute-final.mp4');write_json(out/'qa.json',dict(passed=True,sha256=sha))
    write_json(out/'motion.json',dict(passed=True,sha256=sha))
    job=flow.request(tmp_path,state,'review',dict(sha256=sha,motion_audit='rendered/motion.json'))['pending']
    review=dict(sha256=sha,verdict='pass',claim_visual_match=True,source_labels=True,
                screenshots_readable=True,narrative_complete=True,no_padding=True)
    if motion!='missing':review['motion_review']=motion
    with pytest.raises(ValueError):flow.submit(tmp_path,worker_result(tmp_path,job,review=review))
    after=flow.read(tmp_path/'flow/state.json')
    assert after['pending']['id']==job['id'] and after['status']!='complete'


@pytest.fixture
def actual_clip(tmp_path):
    if not shutil.which('ffmpeg'):pytest.skip('FFmpeg unavailable; codec test was not executed')
    path=tmp_path/'actual-fixture.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=size=64x64:rate=10',
                    '-t','0.3','-an','-c:v','libx264','-pix_fmt','yuv420p',str(path)],check=True,capture_output=True,timeout=30)
    return path


@pytest.mark.parametrize('mode',['preflight_wrong','download_changed','download_metadata_missing','correct'])
def test_media_identity_is_checked_before_transfer_and_before_decode(tmp_path,monkeypatch,actual_clip,mode):
    module=load_script('acquire');out=tmp_path/'attempt';calls=[]
    real_logged=module.run_logged
    def logged(command,path,timeout):
        calls.append(command)
        if command[0] in ('ffprobe','ffmpeg'):return real_logged(command,path,timeout)
        if '--simulate' in command:
            value=dict(id='wrong' if mode=='preflight_wrong' else 'reviewed',duration=.3,formats=[])
            return subprocess.CompletedProcess(command,0,json.dumps(value),'')
        # A different selected video is valid media; decode alone must not pass it.
        shutil.copy2(actual_clip,out/'source.mp4')
        if mode!='download_metadata_missing':write_json(out/'source.info.json',dict(id='reviewed' if mode=='correct' else 'other-video',duration=.3))
        return subprocess.CompletedProcess(command,0,'','')
    monkeypatch.setattr(module,'run_logged',logged)
    monkeypatch.setattr(sys,'argv',['acquire','--url','https://example.org/post/video/1','--page','https://example.org/post',
        '--author','Original creator','--expected-media-id','reviewed','--out',str(out)])
    with contextlib.redirect_stdout(io.StringIO()):assert module.main()==(0 if mode=='correct' else 1)
    record=flow.read(out/'attempt.json')
    if mode=='correct':
        assert record['status']=='downloaded_and_decode_verified'
        assert record['decode']['status']=='passed' and len(calls)==4
        assert media_identity_matches(record,'reviewed')
        return
    assert record['failure_category']=='source_identity_mismatch'
    assert record['expected_media_id']=='reviewed'
    assert record['preflight']['id']==('wrong' if mode=='preflight_wrong' else 'reviewed')
    assert record['decode']['status']=='not_run'
    assert len(calls)==(1 if mode=='preflight_wrong' else 2)
    if mode!='preflight_wrong':assert record['artifacts'][0]['sha256']==digest(actual_clip)


@pytest.mark.parametrize('route',[['--direct'],['--verify-file','local.mp4']])
def test_uncheckable_identity_is_not_silently_ignored(tmp_path,monkeypatch,route):
    module=load_script('acquire')
    monkeypatch.setattr(sys,'argv',['acquire','--url','https://example.org/media','--page','https://example.org/post',
        '--author','creator','--expected-media-id','reviewed','--out',str(tmp_path/'attempt')]+route)
    with pytest.raises(ValueError,match='identity'):module.main()
    assert not (tmp_path/'attempt').exists()


@pytest.mark.parametrize('preflight,downloaded',[('wrong','reviewed'),('reviewed','wrong'),('reviewed',None)])
def test_resume_preserves_but_refuses_old_wrong_media(tmp_path,monkeypatch,preflight,downloaded):
    module=load_script('batch');root=tmp_path/'batch';attempt=root/'000';attempt.mkdir(parents=True)
    media=attempt/'source.mp4';media.write_bytes(b'identity fixture; codec is outside this test')
    item=dict(url='https://example.org/post/video/1',page='https://example.org/post',author='creator',expected_media_id='reviewed')
    record=dict(status='downloaded_and_decode_verified',requested_url=item['url'],page_url=item['page'],observed_author='creator',
        file=str(media),sha256=digest(media),preflight=dict(id=preflight),extracted_metadata=dict(id=downloaded))
    write_json(attempt/'attempt.json',record)
    identity=json.dumps([item],ensure_ascii=False,sort_keys=True);(root/'manifest.json').write_text(identity,encoding='utf-8')
    manifest=tmp_path/'manifest.json';manifest.write_text(identity,encoding='utf-8')
    monkeypatch.setattr(sys,'argv',['batch',str(manifest),'--out',str(root),'--resume'])
    calls=[];monkeypatch.setattr(module.subprocess,'run',lambda *a,**k:calls.append(a))
    with contextlib.redirect_stdout(io.StringIO()):assert module.main()==1
    assert not calls and flow.read(attempt/'attempt.json')==record
    summary=flow.read(root/'summary.json')[0]
    assert summary['failure_category']=='source_identity_mismatch' and not summary['reused_verified_file']


@pytest.mark.parametrize('preflight,downloaded',[('wrong','reviewed'),('reviewed','wrong'),('reviewed',None)])
def test_inventory_does_not_relabel_an_old_file_after_expected_id_changes(tmp_path,preflight,downloaded):
    (tmp_path/'research').mkdir();out=tmp_path/'acquisition/000';out.mkdir(parents=True)
    media=out/'source.mp4';media.write_bytes(b'validity claimed by fixture; identity must still match')
    source=dict(id='post',url='https://example.org/post',video_url='https://example.org/post/video/1',author='creator',
        title='Original',kind='community',summary='fixture',retrieved_at='2026-11-13',tool_reference='fixture',original_page_read=True,expected_media_id='reviewed')
    write_json(tmp_path/'research/evidence.json',dict(sources=[source]));write_json(tmp_path/'research/selection.json',dict(selected=dict(source_ids=['post'])))
    write_json(out/'attempt.json',dict(status='downloaded_and_decode_verified',requested_url=source['video_url'],file=str(media),sha256=digest(media),
        preflight=dict(id=preflight),extracted_metadata=dict(id=downloaded)))
    assert flow.inventory(tmp_path)==[]


def test_matching_preflight_and_download_ids_keep_backward_compatibility():
    record=dict(preflight=dict(id='same'),extracted_metadata=dict(id='same'))
    assert media_identity_matches(record,'same')
    assert media_identity_matches({},None)
    assert not media_identity_matches({},'same')
    assert not media_identity_matches(dict(preflight=None,extracted_metadata=[]),'same')
    assert not media_identity_matches(dict(preflight=dict(id=None),extracted_metadata=dict(id=None)),'None')


def matching_fixture(root,scenes,beats,starts):
    (root/'research').mkdir();(root/'voice').mkdir()
    (root/'media.bin').write_bytes(b'visual matching fixture, not codec evidence')
    (root/'frame.bin').write_bytes(b'frame review fixture')
    sha=digest(root/'media.bin')
    record=dict(status='downloaded_and_decode_verified',file=str(root/'media.bin'),sha256=sha,duration_seconds=120)
    write_json(root/'attempt.json',record)
    write_json(root/'episode.json',dict(max_shot_seconds=2.2,max_card_seconds=2.4,max_source_seconds=80))
    write_json(root/'brief.json',dict(label='fixture',search_name='fresh scene',beats=[dict(phase='evidence',headline='fixture',source_ids=['s'],visual_source_ids=['s'],tags=[tag]) for tag in beats]))
    write_json(root/'voice/timing.json',dict(clauses=[dict(start=start) for start in starts]))
    source=dict(id='s',url='https://example.org/source',author='creator',title='source',kind='primary',summary='fixture',retrieved_at='2026-11-13',tool_reference='fixture',original_page_read=True)
    write_json(root/'research/evidence.json',dict(sources=[source]))
    write_json(root/'shot-bank.json',dict(assets={'s':'attempt.json'},scenes=[dict(id=str(i),asset='s',source_id='s',source_sha256=sha,
        start=start,end=end,tags=[tag],review_note='fixture review',frame_evidence=['frame.bin'],credit='fixture') for i,(start,end,tag) in enumerate(scenes)]))
    return record


def test_many_short_reviewed_windows_cover_the_film_without_false_shortage(tmp_path):
    scenes=[(i*2+.2,i*2+.2+1.2+(i%3)*.2,'detail') for i in range(50)]
    record=matching_fixture(tmp_path,scenes,['detail'],[.35])
    flow.episode.match(tmp_path)
    plan=flow.read(tmp_path/'edit-plan.json');shots=plan['sections'][0]['shots']
    assert sum(s['weight'] for s in shots)==1800
    assert all(isinstance(s['weight'],int) and 0<s['weight']<=48 for s in shots)
    assert not flow.read(tmp_path/'research/gaps.json')['gaps']
    for shot in shots:
        start,end,_=scenes[int(shot['scene_id'])]
        assert start<=shot['source_start'] and shot['source_start']+shot['weight']/30<=end
    validate_ranges([dict(s,duration=s['weight']/30) for s in shots],{'s':record})


def test_short_windows_with_insufficient_total_still_request_more_material(tmp_path):
    scenes=[(i*2+.2,i*2+1.5,'detail') for i in range(20)]
    matching_fixture(tmp_path,scenes,['detail'],[.35])
    with pytest.raises(ValueError,match='visual gaps'):flow.episode.match(tmp_path)
    gaps=flow.read(tmp_path/'research/gaps.json')['gaps']
    assert len(gaps)==1 and gaps[0]['seconds']>30 and gaps[0]['reason']=='no_unused_matching_visual'
    assert 'detail' in gaps[0]['query'] and not (tmp_path/'edit-plan.json').exists()


@pytest.mark.parametrize('reserved_start',[.5,1.0])
def test_short_first_gap_does_not_hide_later_free_interval_or_cross_used_frames(tmp_path,reserved_start):
    record=matching_fixture(tmp_path,[(reserved_start,reserved_start+1.54,'first'),(0,75,'second')],['first','second'],[.35,1.545])
    flow.episode.match(tmp_path)
    sections=flow.read(tmp_path/'edit-plan.json')['sections'];later=sections[1]['shots']
    assert sum(s['weight'] for section in sections for s in section['shots'])==1800
    for s in later:
        start=s['source_start'];end=start+s['weight']/30
        assert end<=reserved_start+.0001 or start>=reserved_start+1.5-.0001
    assert any(s['source_start']>=reserved_start+1.5 for s in later)
    validate_ranges([dict(s,duration=s['weight']/30) for section in sections for s in section['shots']],{'s':record})


@pytest.mark.parametrize('tail_frames',range(1,18))
def test_short_window_allocation_never_strands_a_flash_at_sentence_end(tmp_path,tail_frames):
    # The first sentence has 96 + tail frames. Three reviewed 48-frame
    # windows are available. Greedy 48 + 48 leaves a visible 1..17 frame flash;
    # the matcher must rebalance the remaining allocation before rendering.
    first_frames=96+tail_frames
    scenes=[(0,1.64,'first'),(2,3.64,'first'),(4,5.64,'first'),(10,100,'second')]
    record=matching_fixture(tmp_path,scenes,['first','second'],[.35,first_frames/30+.045])
    flow.episode.match(tmp_path)
    sections=flow.read(tmp_path/'edit-plan.json')['sections']
    shots=[shot for section in sections for shot in section['shots']]
    assert sum(s['weight'] for s in sections[0]['shots'])==first_frames
    assert sum(s['weight'] for s in shots)==1800
    assert all(isinstance(s['weight'],int) and 18<=s['weight']<=66 for s in shots)
    assert not flow.read(tmp_path/'research/gaps.json')['gaps']
    validate_ranges([dict(s,duration=s['weight']/30) for s in shots],{'s':record})


def test_flash_prevention_does_not_invent_frames_when_total_material_is_short(tmp_path):
    # Only 96 reviewed frames for a 100-frame sentence. Splitting or repeating
    # them cannot legitimately supply the four missing frames.
    matching_fixture(tmp_path,[(0,1.64,'first'),(2,3.64,'first'),(10,100,'second')],
                     ['first','second'],[.35,100/30+.045])
    with pytest.raises(ValueError,match='visual gaps'):flow.episode.match(tmp_path)
    gaps=flow.read(tmp_path/'research/gaps.json')['gaps']
    assert any(g['clause']==0 and g['seconds']>=4/30 for g in gaps)
    assert not (tmp_path/'edit-plan.json').exists()


@pytest.mark.parametrize('clause_frames',[1,4,17])
def test_entire_too_short_video_sentence_requires_rewrite_not_a_flash(tmp_path,clause_frames):
    matching_fixture(tmp_path,[(0,3,'first'),(10,100,'second')],
                     ['first','second'],[.35,clause_frames/30+.045])
    with pytest.raises(ValueError,match='visual gaps'):flow.episode.match(tmp_path)
    gaps=flow.read(tmp_path/'research/gaps.json')['gaps']
    assert any(g['clause']==0 and g['seconds']==pytest.approx(clause_frames/30) for g in gaps)
    assert not (tmp_path/'edit-plan.json').exists()


def test_required_details_are_shown_in_order_before_generic_scenery(tmp_path):
    matching_fixture(tmp_path,[(0,2,'leaf'),(3,5,'curtain'),(10,100,'scene')],['scene'],[.35])
    brief=flow.read(tmp_path/'brief.json');brief['beats'][0]['must_show_tags']=['leaf','curtain'];write_json(tmp_path/'brief.json',brief)
    flow.episode.match(tmp_path)
    shots=flow.read(tmp_path/'edit-plan.json')['sections'][0]['shots']
    assert [s['scene_id'] for s in shots[:2]]==['0','1']
    assert sum(s['weight'] for s in shots)==1800


def test_missing_required_detail_cannot_be_replaced_by_generic_footage(tmp_path):
    matching_fixture(tmp_path,[(0,100,'scene')],['scene'],[.35])
    brief=flow.read(tmp_path/'brief.json');brief['beats'][0]['must_show_tags']=['absent-detail'];write_json(tmp_path/'brief.json',brief)
    with pytest.raises(ValueError,match='visual gaps'):flow.episode.match(tmp_path)
    assert flow.read(tmp_path/'research/gaps.json')['gaps']
