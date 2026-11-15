import copy
import json

import pytest

from real_video_agent.download_support import digest,write_json
from real_video_agent.editorial_timeline import original_shots,section_windows
from real_video_agent.episode import match
from real_video_agent.minute_pipeline import validate_ranges


def fixture(root):
    (root/'research').mkdir();(root/'voice').mkdir()
    media=root/'media.bin';media.write_bytes(b'not a codec test; source reservation fixture')
    frame=root/'frame.jpg';frame.write_bytes(b'review fixture')
    sha=digest(media)
    asset=dict(status='downloaded_and_decode_verified',file=str(media),sha256=sha,duration_seconds=30,page_url='https://example.org/source')
    scenes=[dict(id='all',asset='a',source_id='s',source_sha256=sha,start=0,end=30,tags=['scene'],review_note='reviewed',frame_evidence=['frame.jpg'],credit='creator'),
            dict(id='moment',asset='a',source_id='s',source_sha256=sha,start=5,end=8,tags=['moment'],review_note='reviewed key moment',frame_evidence=['frame.jpg'],credit='creator')]
    bank=dict(assets={'a':'attempt.json'},scenes=scenes)
    beat=dict(text='Narration',phase='evidence',headline='Reviewed',source_ids=['s'],visual_source_ids=['s'],tags=['scene'])
    brief=dict(label='fixture',search_name='scene',beats=[copy.deepcopy(beat),copy.deepcopy(beat)])
    brief['beats'][0]['original_after']=dict(scene_id='moment',source_start=5,duration=3,mode='immersive',purpose='Observe complete reviewed action')
    timing=dict(total_duration_seconds=12,clauses=[dict(start=.35,end=1.8),dict(start=5.1,end=11.5)],
                pause_windows=[dict(clause_index=0,start=2,end=5,duration=3,start_frame=60,end_frame=150)])
    write_json(root/'attempt.json',asset)
    write_json(root/'episode.json',dict(max_shot_seconds=2.2,max_card_seconds=2.4,max_source_seconds=30))
    write_json(root/'brief.json',brief);write_json(root/'shot-bank.json',bank);write_json(root/'voice/timing.json',timing)
    write_json(root/'research/evidence.json',dict(sources=[dict(id='s',url=asset['page_url'],author='creator',title='test',kind='primary',summary='fixture',
        retrieved_at='2026-11-13',tool_reference='fixture',original_page_read=True)]))
    return brief,bank,{'a':asset},timing


def test_original_reservation_and_narration_share_exact_frame_clock(tmp_path):
    brief,bank,records,timing=fixture(tmp_path)
    windows=section_windows(timing)
    assert [(w['start_frame'],w['end_frame'],w['mode']) for w in windows]==[(0,60,'narration'),(60,150,'original'),(150,360,'narration')]
    originals,used=original_shots(brief,bank,records,timing,root=tmp_path)
    assert used=={records['a']['sha256']:[(5,8)]}
    assert originals[0]['shots'][0]['duration']==3 and originals[0]['shots'][0]['weight']==90
    match(tmp_path)
    plan=json.loads((tmp_path/'edit-plan.json').read_text('utf-8'))
    assert plan['duration_seconds']==12
    shots=[]
    for section in plan['sections']:
        assert sum(s['weight'] for s in section['shots'])==section['end_frame']-section['start_frame']
        for shot in section['shots']:
            duration=shot['weight']/30;shots.append(dict(shot,duration=duration))
            if shot.get('mode')!='immersive':
                assert shot['source_start']+duration<=5+.001 or shot['source_start']>=8-.001
    assert sum(s['duration'] for s in shots)==pytest.approx(12)
    validate_ranges(shots,records)


def test_matching_inserts_a_real_title_section_without_consuming_source_footage(tmp_path):
    brief,bank,records,timing=fixture(tmp_path)
    timing['total_duration_seconds']=14.8
    timing['clauses'][1].update(start=7.8,end=14.3)
    timing['chapter_title_windows']=[dict(before_clause=1,chapter_id='main',number=1,title='具体的问题',kicker='',duration_seconds=2.8,start=5,end=7.8,start_frame=150,end_frame=234)]
    write_json(tmp_path/'voice/timing.json',timing)
    match(tmp_path)
    plan=json.loads((tmp_path/'edit-plan.json').read_text(encoding='utf-8'))
    titles=[s for s in plan['sections'] if s['mode']=='chapter_title']
    assert len(titles)==1
    assert (titles[0]['start_frame'],titles[0]['end_frame'])==(150,234)
    assert titles[0]['shots'][0]['kind']=='chapter_title'
    assert 'asset' not in titles[0]['shots'][0]
    assert all(a['end_frame']==b['start_frame'] for a,b in zip(plan['sections'],plan['sections'][1:]))


def test_original_audio_window_preserves_reviewed_source_label(tmp_path):
    brief,bank,records,timing=fixture(tmp_path)
    bank['scenes'][1]['footage_label']='官方演示 · 非独立实测'
    originals,_=original_shots(brief,bank,records,timing,root=tmp_path)
    shot=originals[0]['shots'][0]
    assert shot['footage_label']=='官方演示 · 非独立实测 · 原声保留'
    assert '创作者原片' not in shot['footage_label']


def test_original_audio_window_without_source_label_adds_no_source_claim(tmp_path):
    brief,bank,records,timing=fixture(tmp_path)
    originals,_=original_shots(brief,bank,records,timing,root=tmp_path)
    assert originals[0]['shots'][0]['footage_label']=='原声保留'


@pytest.mark.parametrize('mutate',[
    lambda t:t['pause_windows'].append(copy.deepcopy(t['pause_windows'][0])),
    lambda t:t['pause_windows'][0].update(clause_index=9),
    lambda t:t['pause_windows'][0].update(clause_index=True),
    lambda t:t['pause_windows'][0].update(start=1.7,duration=3.3),
    lambda t:t['pause_windows'][0].update(end=5.2,duration=3.2,end_frame=156),
    lambda t:t['pause_windows'][0].update(start_frame=59),
    lambda t:t['pause_windows'][0].update(duration=3.1),
    lambda t:t['pause_windows'][0].update(start=float('nan')),
])
def test_invalid_pause_identity_and_speech_overlaps_fail_early(tmp_path,mutate):
    _,_,_,timing=fixture(tmp_path);mutate(timing)
    with pytest.raises(ValueError):section_windows(timing)


def test_frame_rounding_cannot_move_original_sound_into_spoken_word(tmp_path):
    _,_,_,timing=fixture(tmp_path)
    timing['clauses'][0]['end']=2.01
    timing['pause_windows'][0].update(start=2.011,end=5.011,duration=3,start_frame=60,end_frame=150)
    with pytest.raises(ValueError,match='Frame-quantized'):section_windows(timing)


@pytest.mark.parametrize('change',[dict(scene_id='missing'),dict(duration=2.9),dict(source_start=6),dict(source_id='wrong'),dict(mode='unknown'),dict(purpose='')])
def test_source_after_missing_or_wrong_identity_range_and_reason_rejected(tmp_path,change):
    brief,bank,records,timing=fixture(tmp_path);brief['beats'][0]['original_after'].update(change)
    with pytest.raises(ValueError):original_shots(brief,bank,records,timing,root=tmp_path)


@pytest.mark.parametrize('side',['request','window'])
def test_original_requests_cannot_silently_disappear(tmp_path,side):
    brief,bank,records,timing=fixture(tmp_path)
    if side=='request':brief['beats'][0].pop('original_after')
    else:timing['pause_windows']=[]
    with pytest.raises(ValueError,match='requests and measured'):original_shots(brief,bank,records,timing,root=tmp_path)


@pytest.mark.parametrize('relative',['missing.jpg','../private.jpg'])
def test_original_scene_requires_existing_in_project_frame_evidence(tmp_path,relative):
    brief,bank,records,timing=fixture(tmp_path);bank['scenes'][1]['frame_evidence']=[relative]
    with pytest.raises(ValueError,match='evidence missing or outside'):original_shots(brief,bank,records,timing,root=tmp_path)


def test_truncated_quote_rejected_before_rendering(tmp_path):
    brief,bank,records,timing=fixture(tmp_path)
    brief['beats'][0]['original_after'].update(mode='quote',quote_evidence=dict(transcript='Full sentence.',speaker='Speaker',source_url=records['a']['page_url'],
        source_sha256=records['a']['sha256'],source_start=5,source_end=9,boundaries_reviewed=True,
        review_method='original_caption_and_visual_context',review_note='Complete original caption checked'))
    with pytest.raises(ValueError,match='cut before or after'):original_shots(brief,bank,records,timing,root=tmp_path)


def test_final_quote_is_not_extended_into_unreviewed_outro_hold(tmp_path):
    _,_,_,timing=fixture(tmp_path)
    timing.update(total_duration_seconds=16)
    timing['pause_windows'].append(dict(clause_index=1,start=12,end=15,duration=3))
    with pytest.raises(ValueError,match='trailing narration'):section_windows(timing)


def test_duplicate_scene_id_cannot_replace_reviewed_moment(tmp_path):
    brief,bank,records,timing=fixture(tmp_path);bank['scenes'].append(copy.deepcopy(bank['scenes'][1]))
    with pytest.raises(ValueError,match='unique'):original_shots(brief,bank,records,timing,root=tmp_path)


def test_empty_timeline_is_an_actionable_validation_error():
    with pytest.raises(ValueError,match='needs narration'):section_windows(dict(clauses=[]))


def test_exact_non_frame_quote_uses_ceil_window_without_extending_source(tmp_path):
    from real_video_agent.source_audio import original_windows
    brief,bank,records,timing=fixture(tmp_path)
    records['a']['duration_seconds']=200
    bank['scenes'][1].update(start=168.22,end=174.86)
    event=brief['beats'][0]['original_after']
    event.update(source_start=168.22,duration=200/30,mode='quote',quote_evidence=dict(
        transcript='A complete reviewed sentence.',speaker='Speaker',source_url=records['a']['page_url'],
        source_sha256=records['a']['sha256'],source_start=168.22,source_end=174.86,
        boundaries_reviewed=True,review_method='original_caption_and_visual_context',review_note='Caption checked'))
    timing['pause_windows'][0].update(end=2+200/30,duration=200/30,end_frame=260)
    timing['clauses'][1]['start']=9
    originals,used=original_shots(brief,bank,records,timing,root=tmp_path)
    shot=originals[0]['shots'][0]
    assert shot['duration']==200/30
    assert shot['source_duration']==pytest.approx(6.64)
    assert used[records['a']['sha256']]==[(168.22,174.86)]
    windows=original_windows([dict(shot,start_frame=60)],records,12)
    assert windows[0]['source_end']==174.86
    assert windows[0]['end']==2+200/30
    validate_ranges([shot],records)
    from real_video_agent.shot_rhythm import rhythm_report
    report=rhythm_report(dict(shots=[dict(shot,start_frame=60,end_frame=260)],expected_original_windows=windows))
    assert report['original_windows_preserved'] is True
    assert report['original_windows'][0]['source_end']==174.86
    # A falsely widened quote is still beyond visual review, not rounded down.
    event['quote_evidence']['source_end']=174.88666666666666
    with pytest.raises(ValueError,match='beyond reviewed scene'):
        original_shots(brief,bank,records,timing,root=tmp_path)
    event['quote_evidence']['source_end']=174.86
    for bad_frames in (199,201):
        event['duration']=bad_frames/30
        timing['pause_windows'][0].update(end=2+bad_frames/30,duration=bad_frames/30,end_frame=60+bad_frames)
        with pytest.raises(ValueError):original_shots(brief,bank,records,timing,root=tmp_path)


def test_fractional_quote_video_tail_never_samples_next_unreviewed_frame(tmp_path):
    import subprocess
    import numpy as np
    from PIL import Image
    from real_video_agent.minute_pipeline import video_composite_filter
    source=tmp_path/'source.mp4';clear=tmp_path/'clear.png';target=tmp_path/'result.mp4'
    Image.new('RGBA',(1920,1080),(0,0,0,0)).save(clear)
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i',
        "color=green:s=64x64:r=25:d=1,drawbox=color=red:t=fill:enable='gte(t,0.64)'",
        '-c:v','libx264','-preset','ultrafast','-crf','0',str(source)],check=True,capture_output=True)
    shot=dict(kind='video',mode='quote',duration=20/30,source_duration=.64,source_start=0,
              start_frame=0,end_frame=20,headline='',quote_evidence=dict(source_start=0,source_end=.64))
    subprocess.run(['ffmpeg','-v','error','-y','-i',str(source),'-loop','1','-framerate','30','-i',str(clear),
        '-loop','1','-framerate','30','-i',str(clear),'-filter_complex',video_composite_filter(shot),
        '-map','[out]','-frames:v','20','-c:v','libx264','-preset','ultrafast','-crf','0','-threads','2',str(target)],
        check=True,capture_output=True,timeout=30)
    raw=subprocess.run(['ffmpeg','-v','error','-i',str(target),'-vf','scale=1:1','-f','rawvideo','-pix_fmt','rgb24','-'],
        check=True,capture_output=True,timeout=30).stdout
    pixels=np.frombuffer(raw,dtype=np.uint8).reshape(-1,3)
    assert len(pixels)==20
    assert all(int(g)>int(r)*2 for r,g,_ in pixels), 'Unreviewed red frame leaked into quote tail'


def test_missing_requested_duration_does_not_silently_use_another_pause_length(tmp_path):
    brief,bank,records,timing=fixture(tmp_path);brief['beats'][0]['original_after'].pop('duration')
    with pytest.raises(ValueError,match='requested duration'):original_shots(brief,bank,records,timing,root=tmp_path)


def test_original_ranges_cannot_repeat_under_asset_aliases(tmp_path):
    brief,bank,records,timing=fixture(tmp_path)
    records['alias']=copy.deepcopy(records['a'])
    bank['scenes'].append(dict(bank['scenes'][1],id='alias-moment',asset='alias',end=10))
    brief['beats'][1]['original_after']=dict(scene_id='alias-moment',source_start=7,duration=3,mode='immersive',purpose='Another moment')
    timing['pause_windows'].append(dict(clause_index=1,start=12,end=15,duration=3));timing['total_duration_seconds']=15
    with pytest.raises(ValueError,match='repeat source intervals'):original_shots(brief,bank,records,timing,root=tmp_path)


def test_narration_and_brief_mismatch_is_not_an_index_error(tmp_path):
    brief,bank,records,timing=fixture(tmp_path);brief['beats'].pop()
    with pytest.raises(ValueError,match='beats and measured'):original_shots(brief,bank,records,timing,root=tmp_path)
