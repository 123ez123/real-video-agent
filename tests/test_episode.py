import json
from pathlib import Path

import pytest
from PIL import Image

from real_video_agent.community_evidence import validate_capture, task_template
from real_video_agent.download_support import digest, write_json
from real_video_agent.episode import select, match
from real_video_agent.minute_pipeline import still_motion_filter


def evidence(sid, kind='primary', **kwargs):
    return dict(id=sid,kind=kind,url='https://example.org/'+sid,author=sid,title=sid,summary='Reviewed evidence',
                retrieved_at='2026-11-12',tool_reference='test fixture',original_page_read=True,**kwargs)


def test_selection_requires_primary_community_and_video(tmp_path):
    (tmp_path/'research').mkdir()
    sources=[evidence('official',video_url='https://example.org/v1'),
             evidence('good','community',stance='positive',video_url='https://example.org/v2'),
             evidence('bad','community',stance='negative')]
    write_json(tmp_path/'research/evidence.json',{'sources':sources})
    write_json(tmp_path/'research/topic-candidates.json',{'candidates':[
        dict(id='unsupported',source_ids=['official']),dict(id='supported',source_ids=['official','good','bad'])]})
    assert select(tmp_path)['selected']['id']=='supported'


def capture_source(tmp_path):
    Image.new('RGB',(900,500),'white').save(tmp_path/'capture.jpg')
    return evidence('post','community',test_conditions={'model_version':'unknown'},capture=dict(path='capture.jpg',sha256=digest(tmp_path/'capture.jpg'),
        captured_at='2026-11-12',page_url='https://example.org/post',method='browser_screenshot',visible_author='post',visible_date='2026-11-12'))


def test_capture_rejects_changed_bytes_and_identity(tmp_path):
    source=capture_source(tmp_path);assert validate_capture(tmp_path,source).exists()
    source['capture']['visible_author']='different'
    with pytest.raises(ValueError,match='identity'):validate_capture(tmp_path,source)
    source['capture']['visible_author']='post';(tmp_path/'capture.jpg').write_bytes(b'changed')
    with pytest.raises(ValueError,match='changed'):validate_capture(tmp_path,source)


def test_profile_popularity_cannot_become_hot_post(tmp_path):
    source=capture_source(tmp_path);source.update(hot_label=True,popularity={'scope':'profile','observed_value':1000,'captured_at':'today'})
    with pytest.raises(ValueError,match='hot post'):validate_capture(tmp_path,source)


def test_gaps_request_more_footage_instead_of_looping(tmp_path):
    (tmp_path/'research').mkdir();(tmp_path/'voice').mkdir();(tmp_path/'source.bin').write_bytes(b'media fixture')
    (tmp_path/'frame.jpg').write_bytes(b'frame fixture')
    sha=digest(tmp_path/'source.bin')
    write_json(tmp_path/'attempt.json',dict(status='downloaded_and_decode_verified',file=str(tmp_path/'source.bin'),sha256=sha,duration_seconds=10))
    write_json(tmp_path/'episode.json',dict(max_shot_seconds=2.2,max_card_seconds=2.4))
    write_json(tmp_path/'brief.json',dict(search_name='Different New Model',label='test',beats=[dict(tags=['exact_action'],headline='test',phase='test')]))
    write_json(tmp_path/'voice/timing.json',dict(clauses=[dict(start=.35,end=58.6)]))
    write_json(tmp_path/'research/evidence.json',dict(sources=[evidence('test')]))
    write_json(tmp_path/'shot-bank.json',dict(assets={'a':'attempt.json'},scenes=[dict(id='one',asset='a',source_id='test',source_sha256=sha,start=0,end=3,
        tags=['exact_action'],review_note='fixture review',frame_evidence=['frame.jpg'],credit='fixture')]))
    with pytest.raises(ValueError,match='visual gaps'):match(tmp_path)
    gaps=json.loads((tmp_path/'research/gaps.json').read_text())['gaps']
    assert gaps and 'Different New Model' in gaps[0]['query']
    assert not (tmp_path/'edit-plan.json').exists()


def test_new_model_task_contract_is_not_topic_specific():
    task=task_template('New Model Z','2026-11-12')
    assert task['capture_contract']['model_version']
    assert all('New Model Z' in q['query'] for q in task['tasks'])


def test_image_motion_continues_across_background_cuts():
    assert 'zoompan=' in still_motion_filter(60)
    with pytest.raises(ValueError):still_motion_filter(150,alpha=True,offset_frames=30)
    with pytest.raises(ValueError):still_motion_filter(0)


def test_editorial_choice_and_hold_before_evidence_ranking(tmp_path):
    from real_video_agent.episode import begin
    begin(tmp_path, 'AI video')
    research = tmp_path / 'research'
    sources = [evidence('official', video_url='https://example.org/v1'),
               evidence('good', 'community', video_url='https://example.org/v2'),
               evidence('bad', 'community'), evidence('more', 'community')]
    write_json(research / 'evidence.json', {'sources': sources})
    ids = [s['id'] for s in sources]
    pitch = dict(verdict='produce', audience='短剧编导', first_question='这十二集拍出来了吗？', stakes='开拍前要整理哪些材料',
                 payoff='分清剧集设置和实际产出', source_id='official')
    candidates = [
        dict(id='announcement', source_ids=ids, viewer_pitch=dict(verdict='hold', reason='只有通告')),
        dict(id='missing', source_ids=ids),
        dict(id='unbound', source_ids=ids, viewer_pitch={**pitch, 'source_id': 'outside'}),
        dict(id='unverified', source_ids=ids[:1], viewer_pitch=pitch),
        dict(id='decision', source_ids=ids[:3], viewer_pitch=pitch),
        dict(id='extra-footage', source_ids=ids, viewer_pitch=pitch),
    ]
    write_json(research / 'topic-candidates.json', {'candidates': candidates})
    assert select(tmp_path)['selected']['id'] == 'decision'
    write_json(research / 'topic-candidates.json', {'candidates': candidates[:4]})
    with pytest.raises(ValueError, match='No qualifying viewer pitch'):
        select(tmp_path)
    assert json.loads((research / 'selection.json').read_text())['selected'] is None


def test_first_question_required_for_new_pitches_only(tmp_path):
    from real_video_agent.episode import begin, pitch_issue

    begin(tmp_path, '游戏')
    config = json.loads((tmp_path/'episode.json').read_text())
    pitch = dict(verdict='produce', audience='玩家', stakes='是否值得玩',
                 payoff='看到真实操作', source_id='play')
    topic = dict(viewer_pitch=pitch, source_ids=['play'])
    assert pitch_issue(topic) is None
    assert pitch_issue(topic, require_first_question=config['require_first_question']) == (
        'Missing viewer pitch field: first_question')
    pitch['first_question'] = '这游戏好玩吗？'
    assert pitch_issue(topic, require_first_question=True) is None
