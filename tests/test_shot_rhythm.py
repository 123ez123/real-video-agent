from copy import deepcopy

import pytest

from real_video_agent.shot_rhythm import coalesce_continuous_shots, rhythm_report


def shot(source=0, **kwargs):
    result = dict(kind='video', asset='a', scene_id='s', source_start=source,
                  weight=18, duration=.6, headline='Actual evidence', mode='narration')
    result.update(kwargs)
    return result


def section(*shots, **kwargs):
    result = dict(clause=0, mode='narration', start_frame=0, end_frame=36, shots=list(shots))
    result.update(kwargs)
    return result


def timeline_shot(start, end, source=0, **kwargs):
    return shot(source, start_frame=round(start*30), end_frame=round(end*30),
                duration=end-start, **kwargs)


def test_merge_only_removes_redundant_jobs_without_mutating_inputs():
    sections = [section(shot(), shot(.6))]
    original = deepcopy(sections)
    merged = coalesce_continuous_shots(sections)
    assert sections == original
    assert len(merged[0]['shots']) == 1
    assert merged[0]['shots'][0]['weight'] == 36
    assert merged[0]['shots'][0]['duration'] == pytest.approx(1.2)
    assert merged[0]['shots'][0]['source_start'] == 0
    assert merged[0]['shots'][0]['coalesced_input_segments'] == 2


def test_relative_weights_use_renderer_frame_allocation_not_weight_seconds():
    merged = coalesce_continuous_shots([section(
        shot(0, weight=1), shot(1, weight=1), shot(2, weight=1, scene_id='different'), end_frame=90)])
    assert len(merged[0]['shots']) == 2
    assert merged[0]['shots'][0]['weight'] == 2
    assert merged[0]['shots'][0]['duration'] == 2


@pytest.mark.parametrize('change', [
    {'source_start': .6 + 1/30}, {'source_start': 0}, {'asset': 'b'}, {'scene_id': 'next'},
    {'headline': 'Other claim'}, {'footage_label': 'Official demo'}, {'theme': 'different'},
    {'comparison_panels': [{'label': 'Different side'}]}, {'future_effect': 'new'},
    {'mode': 'quote'}, {'quote_evidence': {'transcript': 'Verbatim'}}, {'quote': 'Verbatim'},
])
def test_source_and_graphic_changes_are_not_collapsed(change):
    right = shot(.6)
    right.update(change)
    assert len(coalesce_continuous_shots([section(shot(), right)])[0]['shots']) == 2


def test_same_capture_with_a_different_video_background_cannot_merge():
    capture = {'path': 'post.png', 'sha256': 'capture-sha'}
    shots = [shot(0, community_capture=capture), shot(.6, asset='other', community_capture=capture)]
    assert len(coalesce_continuous_shots([section(*shots)])[0]['shots']) == 2


@pytest.mark.parametrize('mode', ['original', 'immersive', 'quote'])
def test_original_sound_sections_are_untouched_even_if_shot_mode_is_missing_or_wrong(mode):
    sections = [section(shot(), shot(.6), mode=mode)]
    assert coalesce_continuous_shots(sections) == sections


def test_cross_clause_and_unknown_duration_are_left_untouched():
    sections = [section(shot(), end_frame=18),
                section(shot(.6), clause=1, start_frame=18, end_frame=36)]
    assert coalesce_continuous_shots(sections) == sections
    uncertain = [{'clause': 0, 'shots': [shot(), shot(.6)]}]
    for item in uncertain[0]['shots']:
        del item['duration']
    assert coalesce_continuous_shots(uncertain) == uncertain


def test_explicit_duration_can_establish_continuity_without_frame_bounds():
    sections = [{'clause': 0, 'shots': [shot(), shot(.6)]}]
    assert len(coalesce_continuous_shots(sections)[0]['shots']) == 1


def test_merging_jobs_does_not_claim_a_reduction_in_content_cuts():
    before = rhythm_report({'shots': [timeline_shot(0, .6), timeline_shot(.6, 1.2, .6)]})
    after = rhythm_report({'shots': [timeline_shot(0, 1.2)]})
    assert before['render_segments'] == 2
    assert after['render_segments'] == 1
    assert before['source_continuous_content_runs'] == after['source_continuous_content_runs'] == 1
    assert before['estimated_content_changes'] == after['estimated_content_changes'] == 0
    assert before['short_render_segments_under_1s'] == 2
    assert before['short_content_runs_under_1s'] == 0
    assert any('Fewer render jobs alone' in x for x in before['limits'])


def test_source_jump_differs_from_asset_change_and_graphic_change():
    report = rhythm_report({'shots': [timeline_shot(0, 1), timeline_shot(1, 2, 5),
                                     timeline_shot(2, 3, 6, headline='New overlay'),
                                     timeline_shot(3, 4, 7, asset='b')]})
    assert report['render_segments'] == 4
    assert report['source_continuous_content_runs'] == 3
    assert report['same_asset_source_jump_count'] == 1
    assert report['same_asset_source_jumps'][0]['source_delta_seconds'] == 4
    assert report['short_render_segments_under_1s'] == 0
    assert report['short_content_runs_under_1s'] == 0
    assert len(report['graphic_changes']) == 2


@pytest.mark.parametrize('start', [.9, 1.1])
def test_gaps_or_overlaps_are_rejected(start):
    with pytest.raises(ValueError, match='continuous and ordered'):
        rhythm_report({'shots': [timeline_shot(0, 1), timeline_shot(start, 2)]})


def test_original_window_preservation_is_checked_against_full_expected_window():
    quote = {'transcript': 'A complete statement.', 'speaker': 'Author'}
    timeline = {'shots': [timeline_shot(0, 1),
                          timeline_shot(1, 2, 10, mode='quote', quote_evidence=quote),
                          timeline_shot(2, 4, 11, mode='quote', quote_evidence=quote),
                          timeline_shot(4, 5, 30)],
                'expected_original_windows': [{'start': 1, 'end': 4, 'asset': 'a',
                                               'mode': 'quote', 'source_start': 10, 'source_end': 13}]}
    copy = deepcopy(timeline)
    report = rhythm_report(timeline)
    assert timeline == copy
    assert report['original_window_count'] == 1
    assert report['original_seconds'] == 3
    assert report['original_windows_preserved'] is True
    assert report['original_windows'][0]['quote_evidence'] == quote
    timeline['expected_original_windows'][0]['end'] = 5
    assert rhythm_report(timeline)['original_windows_preserved'] is False


def test_source_jump_inside_original_window_fails_preservation():
    timeline = {'shots': [timeline_shot(0, 1, mode='immersive'),
                          timeline_shot(1, 2, 5, mode='immersive')],
                'expected_original_windows': [{'start': 0, 'end': 2}]}
    report = rhythm_report(timeline)
    assert report['original_window_count'] == 2
    assert report['original_windows_preserved'] is False


def test_without_expected_windows_no_claim_of_preservation_is_made():
    report = rhythm_report({'shots': [timeline_shot(0, 1, mode='immersive')]})
    assert report['original_windows_preserved'] is None
    assert report['preservation_check'] == 'not_evaluated_no_expected_windows'


def test_card_background_change_counts_as_content_change():
    capture = {'path': 'post.png', 'sha256': 'sha'}
    report = rhythm_report({'shots': [timeline_shot(0, 1, kind='card', community_capture=capture),
                                     timeline_shot(1, 2, kind='card', asset='b', community_capture=capture)]})
    assert report['source_continuous_content_runs'] == 2


@pytest.mark.parametrize('weights', [[0, 1], [-1, 1], [float('nan'), 1], [1000, 1]])
def test_invalid_or_empty_frame_allocations_are_rejected(weights):
    with pytest.raises(ValueError):
        coalesce_continuous_shots([section(shot(weight=weights[0]), shot(.6, weight=weights[1]))])
