"""Contract fixtures, not evidence that a machine can judge engaging writing."""
from copy import deepcopy

import pytest

from real_video_agent.narrative_quality import (
    REVIEW_ASPECTS, narrative_review_sha256, validate_narrative_quality,
)


def draft():
    evidence = {'demo': {'id': 'demo', 'claim': 'Synthetic test fixture only.'}}
    brief = {
        'beats': [
            {'text': '你在整理一段采访时，先要解决什么？', 'source_ids': ['demo']},
            {'text': '这个虚构例子先找说话的人，再看哪一句需要保留。', 'source_ids': ['demo']},
        ],
        'narrative_plan': {
            'audience': {'description': '学习剪辑的观众', 'basis': 'assumed', 'basis_note': '编辑假设，没有用户画像证据。'},
            'situation': '面对一段需要整理的采访素材。',
            'main_method': 'value_relevance',
            'main_promise': '解释先明确剪辑目标的原因。',
            'payoffs': [{'question': '先解决什么？', 'setup_beat': 0, 'answer_beats': [1], 'source_ids': ['demo']}],
        },
    }
    return brief, evidence


def reviewed():
    brief, evidence = draft()
    brief['narrative_review'] = {
        'sha256': narrative_review_sha256(brief, evidence),
        'reviewer': 'synthetic_test_fixture', 'verdict': 'pass', 'issues': [],
        'observations': [
            {'aspect': aspect, 'beat_indices': [0, 1], 'observation': 'Synthetic binding fixture; not a real editorial assessment.'}
            for aspect in sorted(REVIEW_ASPECTS)
        ],
    }
    return brief, evidence


def test_legacy_is_opt_in_but_required_new_work_blocks_before_voice():
    brief, evidence = draft()
    del brief['narrative_plan']
    assert validate_narrative_quality(brief, evidence)['enabled'] is False
    with pytest.raises(ValueError, match='plan is required'):
        validate_narrative_quality(brief, evidence, required=True)


def test_declared_pacing_requires_substantive_rhythm_and_case_review_dimensions():
    brief,evidence=reviewed()
    brief['narrative_plan']['chapter_pacing']=[]  # Schema is validated separately at compilation.
    brief['narrative_review']['sha256']=narrative_review_sha256(brief,evidence)
    with pytest.raises(ValueError,match='must cover'):
        validate_narrative_quality(brief,evidence)
    for aspect in ['case_progression','chapter_rhythm']:
        brief['narrative_review']['observations'].append(dict(aspect=aspect,beat_indices=[0,1],observation='Synthetic coverage fixture, not aesthetic approval'))
    assert validate_narrative_quality(brief,evidence)['host_review_current']


def test_draft_structure_does_not_claim_review_or_semantic_quality():
    brief, evidence = draft()
    report = validate_narrative_quality(brief, evidence, require_review=False)
    assert report['host_review_current'] is False
    assert report['semantic_quality_verified_by_program'] is False
    with pytest.raises(ValueError, match='host review is required'):
        validate_narrative_quality(brief, evidence)


def test_current_review_is_bound_and_validator_does_not_mutate_inputs():
    brief, evidence = reviewed()
    before = deepcopy((brief, evidence))
    report = validate_narrative_quality(brief, evidence, required=True)
    assert report['host_review_current'] is True
    assert report['semantic_quality_verified_by_program'] is False
    assert (brief, evidence) == before


@pytest.mark.parametrize('change', ['text', 'plan', 'chapter', 'delivery', 'evidence', 'order'])
def test_changed_review_inputs_are_rejected(change):
    brief, evidence = reviewed()
    if change == 'text':
        brief['beats'][1]['text'] += '改写。'
    elif change == 'plan':
        brief['narrative_plan']['main_promise'] = 'A different promise.'
    elif change == 'chapter':
        brief['chapters'] = [{'id': 'new', 'question': 'Different question'}]
    elif change == 'delivery':
        brief['beats'][1]['delivery'] = {'intent': 'verdict'}
    elif change == 'evidence':
        evidence['demo']['claim'] = 'Changed interpretation.'
    else:
        brief['beats'].reverse()
    with pytest.raises(ValueError, match='stale'):
        validate_narrative_quality(brief, evidence)


@pytest.mark.parametrize('index', [-1, 2, True, '1'])
def test_payoff_indices_reference_actual_beats(index):
    brief, evidence = draft()
    brief['narrative_plan']['payoffs'][0]['answer_beats'] = [index]
    with pytest.raises(ValueError, match='invalid beat index'):
        validate_narrative_quality(brief, evidence, require_review=False)


def test_payoff_cannot_borrow_an_unrelated_source_or_precede_setup():
    brief, evidence = draft()
    evidence['other'] = {'id': 'other'}
    brief['narrative_plan']['payoffs'][0]['source_ids'] = ['other']
    with pytest.raises(ValueError, match='source must support'):
        validate_narrative_quality(brief, evidence, require_review=False)
    payoff = brief['narrative_plan']['payoffs'][0]
    payoff.update(source_ids=['demo'], setup_beat=1, answer_beats=[0])
    with pytest.raises(ValueError, match='follow their setup'):
        validate_narrative_quality(brief, evidence, require_review=False)


def test_review_cannot_be_empty_checkboxes_or_pass_with_issues():
    brief, evidence = reviewed()
    brief['narrative_review']['observations'].pop()
    with pytest.raises(ValueError, match='must cover'):
        validate_narrative_quality(brief, evidence)
    brief, evidence = reviewed()
    brief['narrative_review']['issues'] = ['Beat 1 does not answer the opening question.']
    with pytest.raises(ValueError, match='unresolved issues'):
        validate_narrative_quality(brief, evidence)
    brief['narrative_review']['verdict'] = 'revise'
    with pytest.raises(ValueError, match='requests revision'):
        validate_narrative_quality(brief, evidence)


def test_review_itself_is_excluded_but_referenced_evidence_is_included_in_hash():
    brief, evidence = reviewed()
    before = narrative_review_sha256(brief, evidence)
    brief['narrative_review']['reviewer'] = 'another_actual_reviewer'
    evidence['unrelated'] = {'id': 'unrelated'}
    assert narrative_review_sha256(brief, evidence) == before
    evidence['demo']['claim'] = 'Changed source content'
    assert narrative_review_sha256(brief, evidence) != before


def test_persona_requires_own_observation_and_does_not_ban_first_person():
    brief, evidence = reviewed()
    brief['narrative_plan']['persona'] = {
        'identity': 'Synthetic professional identity, not an actual biography.',
        'source_urls': ['https://example.org/user-supplied-identity'],
        'voice_guidance': 'Explain decisions to a colleague using concrete actions.',
        'first_person_boundary': 'Current interpretation is allowed; personal test claims need evidence.',
    }
    brief['beats'][1]['text'] = '我更在意这个例子能不能回答开头的问题。'
    review = brief['narrative_review']
    review['sha256'] = narrative_review_sha256(brief, evidence)
    with pytest.raises(ValueError, match='declared persona'):
        validate_narrative_quality(brief, evidence)
    review['observations'].append({
        'aspect': 'persona_consistency', 'beat_indices': [1],
        'observation': 'Fixture: first person states editorial priorities, without claiming a personal test.',
    })
    assert validate_narrative_quality(brief, evidence)['host_review_current'] is True
    brief['narrative_plan']['persona']['identity'] = 'Changed identity.'
    with pytest.raises(ValueError, match='stale'):
        validate_narrative_quality(brief, evidence)
