import copy

import pytest

from real_video_agent.longform_plan import chapter_timeline, validate_chapters
from real_video_agent.episode import compile_brief
from real_video_agent.download_support import write_json


def brief_fixture():
    chapters = [
        dict(id=f'ch{i}', title=f'Title {i}', question=f'Question {i}', answer=f'Answer {i}',
             transition=f'Transition {i}', target_seconds=60)
        for i in range(1, 4)
    ]
    beats = [dict(chapter_id=f'ch{chapter}', source_ids=[f's{chapter}', 'shared'])
             for chapter in range(1, 4) for _ in range(2)]
    return {'chapters': chapters, 'beats': beats}


def test_longform_chapters_report_ordered_beats_and_sources():
    result = validate_chapters(brief_fixture(), {'target_duration_seconds': 180})
    assert result['enabled'] is True
    assert result['chapters'] == [
        {'id': 'ch1', 'beat_indices': [0, 1], 'source_ids': ['s1', 'shared']},
        {'id': 'ch2', 'beat_indices': [2, 3], 'source_ids': ['s2', 'shared']},
        {'id': 'ch3', 'beat_indices': [4, 5], 'source_ids': ['s3', 'shared']},
    ]


def test_short_film_without_chapters_remains_compatible():
    assert validate_chapters({'beats': []}, {'target_duration_seconds': 60}) == {'enabled': False, 'chapters': []}


def test_chapter_targets_required_even_for_short_chaptered_plan():
    brief = brief_fixture()
    brief['chapters'][0].pop('target_seconds')
    with pytest.raises(ValueError, match='requires target_seconds'):
        validate_chapters(brief, {'target_duration_seconds': 90})


def test_short_target_still_allows_three_explicit_chapters():
    brief = brief_fixture()
    for chapter in brief['chapters']:
        chapter['target_seconds'] = 30
    assert len(validate_chapters(brief, {'target_duration_seconds': 90})['chapters']) == 3


@pytest.mark.parametrize('mutate,match', [
    (lambda b: b.pop('chapters'), 'requires'),
    (lambda b: b['chapters'].__setitem__(1, copy.deepcopy(b['chapters'][0])), 'unique'),
    (lambda b: b['chapters'][0].__setitem__('question', ' '), 'nonempty'),
    (lambda b: b['chapters'][0].__setitem__('target_seconds', True), 'positive finite'),
    (lambda b: b['chapters'][0].__setitem__('target_seconds', float('nan')), 'positive finite'),
    (lambda b: b['beats'][2].__setitem__('chapter_id', 'missing'), 'missing'),
    (lambda b: (b['beats'][2].__setitem__('chapter_id', 'ch1'), b['beats'][3].__setitem__('chapter_id', 'ch2'), b['beats'][4].__setitem__('chapter_id', 'ch1')), 'return'),
    (lambda b: b['beats'][2].__setitem__('chapter_id', 'ch3'), 'skip'),
    (lambda b: b['beats'][0].__setitem__('source_ids', []), 'source_ids'),
    (lambda b: b['beats'][1].__setitem__('chapter_id', 'ch2'), 'at least two'),
    (lambda b: b['chapters'][0].__setitem__('target_seconds', 20), 'within 15%'),
])
def test_rejects_invalid_chapter_and_beat_structure(mutate, match):
    brief = brief_fixture()
    mutate(brief)
    with pytest.raises(ValueError, match=match):
        validate_chapters(brief, {'target_duration_seconds': 180})


def test_chapter_timeline_uses_measured_frames_and_original_pauses():
    brief = brief_fixture()
    clauses = [dict(start=.35 + i * 30, end=10 + i * 30) for i in range(6)]
    clauses[2]['start'] = 60
    timing = dict(clauses=clauses, total_duration_seconds=180,
                  pause_windows=[dict(clause_index=1, start=40, end=50, duration=10)])
    result = chapter_timeline(brief, timing, {'target_duration_seconds': 180, 'max_duration_seconds': 180})
    assert result['chapters'] == [
        {'id': 'ch1', 'title': 'Title 1', 'question': 'Question 1', 'answer': 'Answer 1',
         'transition': 'Transition 1', 'target_seconds': 60.0, 'start_frame': 0, 'end_frame': 1500,
         'start_seconds': 0, 'end_seconds': 50, 'duration_seconds': 50, 'original_audio_seconds': 10.0},
        {'id': 'ch2', 'title': 'Title 2', 'question': 'Question 2', 'answer': 'Answer 2',
         'transition': 'Transition 2', 'target_seconds': 60.0, 'start_frame': 1500, 'end_frame': 3609,
         'start_seconds': 50, 'end_seconds': 120.3, 'duration_seconds': 70.3, 'original_audio_seconds': 0},
        {'id': 'ch3', 'title': 'Title 3', 'question': 'Question 3', 'answer': 'Answer 3',
         'transition': 'Transition 3', 'target_seconds': 60.0, 'start_frame': 3609, 'end_frame': 5400,
         'start_seconds': 120.3, 'end_seconds': 180, 'duration_seconds': 59.7, 'original_audio_seconds': 0},
    ]


@pytest.mark.parametrize('total', [53.9, 63.1])
def test_chapter_timeline_enforces_measured_duration_window(total):
    brief = brief_fixture()
    timing = dict(clauses=[dict(start=i, end=i + 1) for i in range(6)], total_duration_seconds=total)
    with pytest.raises(ValueError, match='90..105%'):
        chapter_timeline(brief, timing, {'target_duration_seconds': 180, 'max_duration_seconds': 200})


def test_chapter_timeline_uses_config_target_and_cap_not_chapter_sum():
    brief = brief_fixture()
    for chapter in brief['chapters']:
        chapter['target_seconds'] = 50
    timing = dict(clauses=[dict(start=i*20+.35, end=i*20+10) for i in range(6)], total_duration_seconds=140)
    with pytest.raises(ValueError, match='90..105%'):
        chapter_timeline(brief, timing, {'target_duration_seconds': 180, 'max_duration_seconds': 180})
    timing['total_duration_seconds'] = 180
    with pytest.raises(ValueError, match='configured maximum'):
        chapter_timeline(brief, timing, {'target_duration_seconds': 180, 'max_duration_seconds': 170})


@pytest.mark.parametrize('actual,accepted',[(431.9,False),(432,True),(480,True),(480.001,False)])
def test_eight_minute_measured_timeline_obeys_90_to_105_percent_and_hard_cap(actual,accepted):
    brief=brief_fixture()
    for chapter in brief['chapters']:
        chapter['target_seconds']=160
    # Six equal clauses spread across three chapters, with a complete frame clock.
    step=actual/6
    clauses=[dict(start=i*step+.01,end=(i+1)*step-.01) for i in range(6)]
    timing=dict(clauses=clauses,total_duration_seconds=actual)
    config={'target_duration_seconds':480,'max_duration_seconds':480}
    if accepted:
        result=chapter_timeline(brief,timing,config)
        assert result['actual_seconds']==actual
    else:
        with pytest.raises(ValueError,match='duration'):
            chapter_timeline(brief,timing,config)


@pytest.mark.parametrize('beat_count,accepted',[(90,True),(91,False)])
def test_eight_minute_brief_allows_up_to_90_chaptered_beats(tmp_path,beat_count,accepted):
    research=tmp_path/'research';research.mkdir()
    write_json(tmp_path/'episode.json',dict(keywords='topic',target_duration_seconds=480,
        max_duration_seconds=480,timing_mode='natural',max_source_seconds=60,
        voice='zh-CN-YunxiNeural',rate='+10%',pitch='+1Hz',gap_seconds=.12,
        voice_profile='expressive_natural'))
    source=dict(id='source',url='https://example.org/source',author='Author',title='Title',kind='primary',
        summary='Summary',retrieved_at='2026-11-13',tool_reference='test fixture',original_page_read=True)
    write_json(research/'evidence.json',dict(sources=[source]))
    write_json(research/'selection.json',dict(selected=dict(id='topic')))
    chapters=[dict(id=f'ch{i}',title=f'Title {i}',question=f'Question {i}',answer=f'Answer {i}',
        transition=f'Transition {i}',target_seconds=160) for i in range(1,4)]
    counts=[beat_count//3+(i<beat_count%3) for i in range(3)]
    beats=[dict(chapter_id=f'ch{i+1}',text=f'Beat {n}',tags=['source'],source_ids=['source'])
        for i,count in enumerate(counts) for n in range(count)]
    write_json(tmp_path/'brief.json',dict(topic_id='topic',title='Title',editorial_note='Note',
        chapters=chapters,beats=beats))
    if accepted:
        result=compile_brief(tmp_path)
        assert result['clauses']==90
    else:
        with pytest.raises(ValueError,match='90'):
            compile_brief(tmp_path)


def test_chapter_timeline_rejects_mismatched_and_nonfinite_timing():
    brief = brief_fixture()
    timing = dict(clauses=[dict(start=0, end=1)] * 5, total_duration_seconds=180)
    with pytest.raises(ValueError, match='count'):
        chapter_timeline(brief, timing)
    timing['clauses'] = [dict(start=0, end=1)] * 6
    timing['clauses'][0]['start'] = float('nan')
    with pytest.raises(ValueError, match='finite'):
        chapter_timeline(brief, timing)
