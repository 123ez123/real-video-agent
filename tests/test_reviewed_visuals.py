from pathlib import Path
import wave

import pytest
from PIL import Image

from real_video_agent.download_support import digest
from real_video_agent.download_support import write_json
from real_video_agent.episode import match
from real_video_agent.editorial_gates import audio_packet
from real_video_agent import autopilot as controller
from real_video_agent.autopilot import has_complete_promoted_visual_plan, promoted_visual_coverage
from real_video_agent.reviewed_visuals import reviewed_still_label, reviewed_text_sha256, validate_reviewed_sequence


def still(tmp_path, name='source.png', crop=None):
    path=tmp_path/name
    Image.new('RGB',(600,400),'white').save(path)
    return {'kind':'reviewed_still','duration':8,'reviewed_visual':{
        'path':str(path),'sha256':digest(path),'page_url':'https://example.org/chart',
        'author':'Ardit','evidence_type':'original_attached_image','crop':crop,
        'purpose':'inspect chart axes','capture_context':{
            'path':str(path),'sha256':digest(path),'page_url':'https://example.org/chart',
            'method':'browser_screenshot','translation':'browser auto-translation'},
        'host_review_binding':{'review_id':'review-1','reviewed_beat_id':'beat-1',
            'reviewed_text_sha256':reviewed_text_sha256('Exact narration.'),'reviewed_at':'2026-11-14T10:00:00+08:00'}}}


def test_still_sequence_accepts_bound_source_and_rejects_long_views(tmp_path):
    assert len(validate_reviewed_sequence([still(tmp_path)]))==1
    shot=still(tmp_path)
    shot['duration']=8.01
    with pytest.raises(ValueError,match='8 seconds'):
        validate_reviewed_sequence([shot])


def test_distinct_crops_are_allowed_but_same_region_cannot_repeat(tmp_path):
    first=still(tmp_path,crop=[0,0,0.5,1])
    second=still(tmp_path,crop=[0.5,0,0.5,1])
    assert len(validate_reviewed_sequence([first,second]))==2
    with pytest.raises(ValueError,match='region repeated'):
        validate_reviewed_sequence([first,still(tmp_path,crop=[0,0,0.5,1])])


def test_capture_context_must_match_page_and_image_hash(tmp_path):
    shot=still(tmp_path)
    shot['reviewed_visual']['capture_context']['page_url']='https://elsewhere.example'
    with pytest.raises(ValueError,match='same source page'):
        validate_reviewed_sequence([shot])


def test_still_label_uses_chinese_media_type_and_translation_context(tmp_path):
    visual=still(tmp_path)['reviewed_visual']
    visual['capture_context']['translation']='browser auto-translation'
    assert reviewed_still_label(visual)=='作者原图 · Ardit · 浏览器译文'
    visual['evidence_type']='browser_screenshot'
    assert reviewed_still_label(visual)=='原帖截图 · Ardit · 浏览器译文'


def test_full_bleed_is_limited_to_explicitly_cropped_original_artwork(tmp_path):
    shot=still(tmp_path,crop=[0,0,1,1])
    shot['reviewed_visual']['presentation']='full_bleed'
    assert len(validate_reviewed_sequence([shot]))==1
    shot['reviewed_visual']['evidence_type']='browser_screenshot'
    with pytest.raises(ValueError,match='Full-bleed presentation'):
        validate_reviewed_sequence([shot])


def test_episode_match_preserves_explicit_beat_frames_for_still_sequence(tmp_path):
    (tmp_path/'research').mkdir();(tmp_path/'voice').mkdir()
    media=tmp_path/'media.bin';media.write_bytes(b'verified source fixture')
    visual=still(tmp_path)['reviewed_visual']
    visual['path']=Path(visual['path']).name
    visual['capture_context']['path']=Path(visual['capture_context']['path']).name
    beat_text='Exact narration.'
    write_json(tmp_path/'episode.json',{'continuity_edit':True})
    write_json(tmp_path/'research/evidence.json',{'sources':[{
        'id':'chart','kind':'primary','url':'https://example.org/chart','author':'Ardit','title':'Chart',
        'summary':'Original chart','retrieved_at':'2026-11-14','tool_reference':'fixture','original_page_read':True}]})
    write_json(tmp_path/'brief.json',{'search_name':'Chart','label':'test','beats':[{
        'text':beat_text,'source_ids':['chart'],'tags':['chart'],'phase':'证据','headline':'图表',
        'reviewed_visual_sequence':[{'kind':'reviewed_still','duration_frames':150,'reviewed_visual':visual,
            'phase':'原始图表','headline':'作者给出的测量结果'}]}]})
    write_json(tmp_path/'voice/timing.json',{'total_duration_seconds':5,'clauses':[{'start':.35,'end':4.3}]})
    write_json(tmp_path/'shot-bank.json',{'assets':{'a':'asset.json'},'scenes':[]})
    write_json(tmp_path/'asset.json',{'status':'downloaded_and_decode_verified','file':str(media),
        'sha256':digest(media),'duration_seconds':10})
    result=match(tmp_path)
    plan=__import__('json').loads((tmp_path/'edit-plan.json').read_text(encoding='utf-8'))
    assert result['shots']==1
    assert plan['sections'][0]['shots'][0]['duration_frames']==150
    assert plan['sections'][0]['shots'][0]['kind']=='reviewed_still'
    assert plan['sections'][0]['shots'][0]['headline']=='作者给出的测量结果'
    matching=__import__('json').loads((tmp_path/'research/matching.json').read_text(encoding='utf-8'))
    assert matching['explicit_reviewed_sequence_matches']==1
    assert matching['matches'][0]['matching_method']=='host-authored reviewed_visual_sequence'
    brief=__import__('json').loads((tmp_path/'brief.json').read_text(encoding='utf-8'))
    brief['beats'][0]['reviewed_visual_sequence'][0]['reviewed_visual']['page_url']='https://unauthorized.example'
    write_json(tmp_path/'brief.json',brief)
    with pytest.raises(ValueError,match='not bound to a beat evidence'):
        match(tmp_path)


def promoted_still_project(tmp_path):
    (tmp_path/'research').mkdir(exist_ok=True);(tmp_path/'voice').mkdir(exist_ok=True)
    image=tmp_path/'research/chart.png';Image.new('RGB',(600,400),'white').save(image)
    text='Exact narration.'
    visual={'path':'research/chart.png','sha256':digest(image),'page_url':'https://example.org/chart',
        'author':'Ardit','evidence_type':'original_attached_image','purpose':'read the chart values',
        'capture_context':{'path':'research/chart.png','sha256':digest(image),'page_url':'https://example.org/chart',
            'method':'browser_screenshot','translation':'original'},
        'host_review_binding':{'review_id':'r1','reviewed_beat_id':'beat-0',
            'reviewed_text_sha256':reviewed_text_sha256(text),'reviewed_at':'2026-11-14T10:00:00+08:00'}}
    with wave.open(str(tmp_path/'voice/narration.wav'),'wb') as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(8000);f.writeframes(b'\x01\x00'*40000)
    write_json(tmp_path/'episode.json',{'audio_promoted':True,'require_audio_review':True,'continuity_edit':False,
        'max_source_seconds':24,'max_card_seconds':8,'max_shot_seconds':2.2})
    write_json(tmp_path/'script.json',{'clauses':[text]})
    write_json(tmp_path/'voice/timing.json',{'total_duration_seconds':5,
        'sha256':digest(tmp_path/'voice/narration.wav'),'clauses':[{'text':text,'start':.35,'end':4.5}]})
    write_json(tmp_path/'research/evidence.json',{'sources':[{
        'id':'chart','kind':'primary','url':'https://example.org/chart','author':'Ardit','title':'Chart',
        'summary':'Original chart','retrieved_at':'2026-11-14','tool_reference':'fixture','original_page_read':True}]})
    write_json(tmp_path/'brief.json',{'search_name':'Chart','label':'test','beats':[{
        'text':text,'source_ids':['chart'],'tags':['chart'],'phase':'证据','headline':'图表',
        'reviewed_visual_sequence':[{'kind':'reviewed_still','duration_frames':150,'reviewed_visual':visual}]}]})
    write_json(tmp_path/'shot-bank.json',{'assets':{},'scenes':[]})
    packet=audio_packet(tmp_path)
    write_json(tmp_path/'research/audio-review.json',{'sha256':packet['sha256'],'reviewer':'user','verdict':'pass',
        'issues':[],'listening_method':'user_acceptance','user_acceptance':True,'approval_note':'Use this bound audio.'})
    return image


def test_promoted_still_plan_accepts_exact_hash_bound_coverage_without_video_inventory(tmp_path):
    promoted_still_project(tmp_path)
    assert has_complete_promoted_visual_plan(tmp_path)
    report=promoted_visual_coverage(tmp_path)
    assert report['status']=='accepted_after_match_validation'
    assert report['duration_seconds']==5
    assert report['total_frames']==150
    assert report['still_frames']==150 and report['video_frames']==0
    assert report['raw_inventory_estimate_used'] is False
    assert (tmp_path/'research/visual-coverage.json').is_file()


def test_promoted_plan_with_missing_sequence_cannot_bypass_inventory_gate(tmp_path):
    promoted_still_project(tmp_path)
    brief=__import__('json').loads((tmp_path/'brief.json').read_text(encoding='utf-8'))
    del brief['beats'][0]['reviewed_visual_sequence']
    write_json(tmp_path/'brief.json',brief)
    assert not has_complete_promoted_visual_plan(tmp_path)
    assert promoted_visual_coverage(tmp_path) is None
    assert not (tmp_path/'research/visual-coverage.json').exists()


def test_promoted_plan_stale_still_hash_fails_closed_and_invalidates_coverage_report(tmp_path):
    image=promoted_still_project(tmp_path)
    promoted_visual_coverage(tmp_path)
    image.write_bytes(b'changed after review')
    with pytest.raises(ValueError,match='changed after host review'):
        promoted_visual_coverage(tmp_path)
    assert not (tmp_path/'research/visual-coverage.json').exists()


def test_acquire_uses_exact_reviewed_plan_and_records_coverage_not_inventory(tmp_path,monkeypatch):
    promoted_still_project(tmp_path)
    state={'schema':'keyword-to-film/v1','stage':'acquire','pending':None,'history':[],'rounds':{},
        'max_rounds':5,'status':'running','keywords':'chart','as_of_date':'2026-11-14','free_online':False}
    (tmp_path/'flow/jobs').mkdir(parents=True)
    write_json(tmp_path/'flow/state.json',state)
    monkeypatch.setattr(controller.episode,'acquire',lambda root:{'new_candidates':0})
    monkeypatch.setattr(controller,'inventory',lambda root:pytest.fail('Exact plan must supersede coarse inventory'))
    monkeypatch.setattr(controller,'inventory_requirement',lambda root,config:pytest.fail('No duration multiplier after exact plan validation'))
    result=controller.advance(tmp_path)
    assert result['stage']=='match' and result['pending'] is None
    event=next(row for row in result['history'] if row['event']=='acquired_with_reviewed_visual_coverage')
    assert event['raw_inventory_estimate_used'] is False
    assert event['still_frames']==150 and event['video_frames']==0


def test_acquire_rejects_stale_complete_plan_without_inventory_bypass(tmp_path,monkeypatch):
    image=promoted_still_project(tmp_path)
    image.write_bytes(b'changed after host review')
    state={'schema':'keyword-to-film/v1','stage':'acquire','pending':None,'history':[],'rounds':{},
        'max_rounds':5,'status':'running','keywords':'chart','as_of_date':'2026-11-14','free_online':False}
    (tmp_path/'flow/jobs').mkdir(parents=True)
    write_json(tmp_path/'flow/state.json',state)
    monkeypatch.setattr(controller.episode,'acquire',lambda root:{'new_candidates':0})
    monkeypatch.setattr(controller,'inventory',lambda root:pytest.fail('Stale full plan cannot reach raw inventory fallback'))
    monkeypatch.setattr(controller,'inventory_requirement',lambda root,config:pytest.fail('Stale full plan cannot use video budget'))
    result=controller.advance(tmp_path)
    assert result['pending']['kind']=='inspect'
    assert 'changed after host review' in result['pending']['payload']['validation_error']
