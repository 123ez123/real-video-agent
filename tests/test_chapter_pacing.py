import copy

import pytest

from real_video_agent.chapter_pacing import compile_chapter_pacing


@pytest.fixture
def brief():
    return {
        'chapters': [{'id': 'hook'}, {'id': 'story'}, {'id': 'end'}],
        'beats': [
            {'chapter_id': 'hook', 'source_ids': ['s1']},
            {'chapter_id': 'story', 'source_ids': ['s2']},
            {'chapter_id': 'story', 'source_ids': ['s3']},
            {'chapter_id': 'end', 'source_ids': ['s4']},
        ],
        'narrative_plan': {'chapter_pacing': [
            {'chapter_id': 'hook', 'role': 'opening', 'case_beats': [0], 'payoff_beat': 0,
             'bridge': '先建立问题。'},
            {'chapter_id': 'story', 'role': 'main', 'case_beats': [1], 'payoff_beat': 2,
             'bridge': '把问题落到镜头。',
             'entrance': {'title': '先讲清一件事', 'kicker': '从人物目标开始', 'duration_seconds': 2.5}},
            {'chapter_id': 'end', 'role': 'closing', 'case_beats': [3], 'payoff_beat': 3,
             'bridge': '回到可执行的检查。'},
        ]},
    }


def test_legacy_fallback_and_required_missing(brief):
    old = copy.deepcopy(brief)
    del old['narrative_plan']['chapter_pacing']
    assert compile_chapter_pacing(old, {}) == {'enabled': False, 'chapter_titles': []}
    with pytest.raises(ValueError, match='missing'):
        compile_chapter_pacing(old, {'require_chapter_pacing': True})


def test_valid_plan_derives_first_case_index_and_frame_quantized_duration(brief):
    brief['narrative_plan']['chapter_pacing'][1]['case_beats'] = [2]
    result = compile_chapter_pacing(brief, {'require_chapter_pacing': False})
    assert result == {'enabled': True, 'chapter_titles': [{
        'before_clause': 1, 'chapter_id': 'story', 'number': 1,
        'title': '先讲清一件事', 'kicker': '从人物目标开始',
        'duration_seconds': 2.5,
    }]}


@pytest.mark.parametrize('index', [True, -1, 4])
def test_case_beat_indices_must_be_valid_non_bool_indices(brief, index):
    brief['narrative_plan']['chapter_pacing'][1]['case_beats'] = [index]
    with pytest.raises(ValueError, match='case_beats'):
        compile_chapter_pacing(brief, {})


def test_case_and_payoff_beats_must_belong_to_the_declared_chapter(brief):
    brief['narrative_plan']['chapter_pacing'][1]['case_beats'] = [0]
    with pytest.raises(ValueError, match='case_beats'):
        compile_chapter_pacing(brief, {})
    brief = copy.deepcopy(brief)
    brief['narrative_plan']['chapter_pacing'][1]['case_beats'] = [1]
    brief['narrative_plan']['chapter_pacing'][1]['payoff_beat'] = 3
    with pytest.raises(ValueError, match='payoff_beat'):
        compile_chapter_pacing(brief, {})


def test_main_chapter_requires_entrance(brief):
    del brief['narrative_plan']['chapter_pacing'][1]['entrance']
    with pytest.raises(ValueError, match='Main chapters require'):
        compile_chapter_pacing(brief, {})


@pytest.mark.parametrize('duration', [float('nan'), float('inf'), True, 1.9, 5.1])
def test_entrance_duration_rejects_nonfinite_bool_and_out_of_range(brief, duration):
    brief['narrative_plan']['chapter_pacing'][1]['entrance']['duration_seconds'] = duration
    with pytest.raises(ValueError, match='duration_seconds'):
        compile_chapter_pacing(brief, {})


def test_chapter_ids_must_be_unique_and_rows_must_follow_chapter_order(brief):
    duplicate = copy.deepcopy(brief)
    duplicate['narrative_plan']['chapter_pacing'][2]['chapter_id'] = 'story'
    with pytest.raises(ValueError, match='unique'):
        compile_chapter_pacing(duplicate, {})
    misordered = copy.deepcopy(brief)
    misordered['narrative_plan']['chapter_pacing'][1], misordered['narrative_plan']['chapter_pacing'][2] = (
        misordered['narrative_plan']['chapter_pacing'][2], misordered['narrative_plan']['chapter_pacing'][1]
    )
    with pytest.raises(ValueError, match='order and coverage'):
        compile_chapter_pacing(misordered, {})


@pytest.mark.parametrize(('field', 'bad_value'), [
    ('chapter_id', ['story']),
    ('role', ['main']),
])
def test_malformed_row_identifiers_raise_value_error(brief, field, bad_value):
    brief['narrative_plan']['chapter_pacing'][1][field] = bad_value
    with pytest.raises(ValueError):
        compile_chapter_pacing(brief, {})


def test_opening_cannot_have_an_entrance_and_sources_are_required(brief):
    brief['narrative_plan']['chapter_pacing'][0]['entrance'] = {
        'title': '开场', 'duration_seconds': 2,
    }
    with pytest.raises(ValueError, match='opening chapter'):
        compile_chapter_pacing(brief, {})
    brief = copy.deepcopy(brief)
    del brief['narrative_plan']['chapter_pacing'][0]['entrance']
    brief['beats'][1]['source_ids'] = []
    with pytest.raises(ValueError, match='source_ids'):
        compile_chapter_pacing(brief, {})
