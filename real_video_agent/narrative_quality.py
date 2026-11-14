"""Bind a host's pre-voice editorial review to its actual script and evidence.

No keyword heuristic, retention score, or automatic semantic judgement is used.
The validator checks contracts; the host must read and assess the actual writing.
"""
import hashlib
import json


METHODS = frozenset({
    'value_relevance', 'mystery_causal', 'real_contrast',
    'goal_obstacle', 'result_first', 'prediction_validation',
})
REVIEW_ASPECTS = frozenset({
    'audience_relevance', 'promise_payoff', 'progression',
    'spoken_warmth', 'evidence_honesty',
})


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'Narrative {label} needs nonempty text')


def _indices(value, beats, label):
    if not isinstance(value, list) or not value:
        raise ValueError(f'Narrative {label} needs beat indices')
    if any(type(i) is not int or not 0 <= i < len(beats) for i in value):
        raise ValueError(f'Narrative {label} references an invalid beat index')
    if len(set(value)) != len(value):
        raise ValueError(f'Narrative {label} repeats a beat index')
    return value


def narrative_review_sha256(brief, evidence):
    """Hash all brief fields except the review itself, plus referenced sources.

    Evidence is the episode's source-ID-indexed dictionary. Changing a source
    annotation, chapter, narration, delivery, or plan invalidates the review.
    Media-byte integrity remains the responsibility of the source validators.
    """
    if not isinstance(brief, dict) or not isinstance(evidence, dict):
        raise ValueError('Narrative fingerprint needs brief and indexed evidence objects')
    beats = brief.get('beats')
    if not isinstance(beats, list) or not beats:
        raise ValueError('Narrative fingerprint needs a nonempty beats list')
    source_ids = set()
    for beat in beats:
        if not isinstance(beat, dict) or not isinstance(beat.get('source_ids'), list):
            raise ValueError('Narrative beat needs source_ids')
        for sid in beat['source_ids']:
            if not isinstance(sid, str) or not sid or sid not in evidence:
                raise ValueError('Narrative beat references unknown source')
            source_ids.add(sid)
    payload = {
        'brief': {key: value for key, value in brief.items() if key != 'narrative_review'},
        'evidence': {sid: evidence[sid] for sid in sorted(source_ids)},
    }
    return hashlib.sha256(json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
        allow_nan=False,
    ).encode('utf-8')).hexdigest()


def validate_narrative_quality(brief, evidence, *, required=False, require_review=True, continuity_required=False):
    """Validate references and current host review, never the quality of prose.

    With require_review=False, validate a draft plan before editorial review.
    The production pre-TTS call must retain require_review=True. Legacy briefs
    without this opt-in contract are unaffected unless required=True.
    """
    if type(required) is not bool or type(require_review) is not bool:
        raise ValueError('Narrative requirement flags must be boolean')
    if not isinstance(brief, dict) or not isinstance(evidence, dict):
        raise ValueError('Narrative validation needs brief and indexed evidence objects')
    if type(continuity_required) is not bool:
        raise ValueError('Continuity requirement must be boolean')
    present = 'narrative_plan' in brief or 'narrative_review' in brief or continuity_required
    report = {
        'enabled': required or present,
        'semantic_quality_verified_by_program': False,
        'limits': ['Only structure and review bindings are checked; the host must judge meaning, warmth, and evidence honesty.'],
    }
    if not report['enabled']:
        return report
    current_hash = narrative_review_sha256(brief, evidence)
    beats = brief['beats']
    plan = brief.get('narrative_plan')
    if not isinstance(plan, dict):
        raise ValueError('Narrative plan is required before voice generation')
    audience = plan.get('audience')
    if not isinstance(audience, dict) or audience.get('basis') not in ('known', 'assumed'):
        raise ValueError('Narrative audience needs a known or assumed basis')
    for key in ('description', 'basis_note'):
        _text(audience.get(key), f'audience {key}')
    for key in ('situation', 'main_promise'):
        _text(plan.get(key), key)
    persona = plan.get('persona')
    required_aspects = set(REVIEW_ASPECTS)
    if 'chapter_pacing' in plan:
        required_aspects.update({'case_progression','chapter_rhythm'})
    if 'persona' in plan:
        if not isinstance(persona, dict):
            raise ValueError('Narrative persona must be an object')
        for key in ('identity', 'voice_guidance', 'first_person_boundary'):
            _text(persona.get(key), f'persona {key}')
        refs = persona.get('source_urls')
        if not isinstance(refs, list) or not refs or any(
            not isinstance(ref, str) or not ref.startswith(('https://', 'http://')) for ref in refs
        ):
            raise ValueError('Narrative persona needs source_urls for host verification')
        required_aspects.add('persona_consistency')
    if not isinstance(plan.get('main_method'), str) or plan['main_method'] not in METHODS:
        raise ValueError('Narrative main_method must select one supported method')
    payoffs = plan.get('payoffs')
    if not isinstance(payoffs, list) or not payoffs:
        raise ValueError('Narrative plan needs a question-to-evidence payoff map')
    for payoff in payoffs:
        if not isinstance(payoff, dict):
            raise ValueError('Narrative payoff must be an object')
        _text(payoff.get('question'), 'payoff question')
        setup = _indices([payoff.get('setup_beat')], beats, 'setup')[0]
        answers = _indices(payoff.get('answer_beats'), beats, 'answer')
        if any(i < setup for i in answers):
            raise ValueError('Narrative payoff answers must follow their setup (or share its beat)')
        source_ids = payoff.get('source_ids')
        if not isinstance(source_ids, list) or not source_ids:
            raise ValueError('Narrative payoff needs supporting source_ids')
        answer_sources = {sid for i in answers for sid in beats[i]['source_ids']}
        for sid in source_ids:
            if not isinstance(sid, str) or sid not in evidence or sid not in answer_sources:
                raise ValueError('Narrative payoff source must support a referenced answer beat')
        if any(not set(beats[i]['source_ids']).intersection(source_ids) for i in answers):
            raise ValueError('Narrative every answer beat needs a mapped supporting source')
    report.update(sha256=current_hash, main_method=plan['main_method'], payoffs=len(payoffs), host_review_current=False)
    from .editorial_gates import continuity_check
    report['continuity'] = continuity_check(brief, required=continuity_required, require_review=False)
    if not require_review:
        return report
    review = brief.get('narrative_review')
    if not isinstance(review, dict):
        raise ValueError('Narrative host review is required before voice generation')
    if review.get('sha256') != current_hash:
        raise ValueError('Narrative review is stale: current script, plan, or evidence changed')
    _text(review.get('reviewer'), 'reviewer')
    if review.get('verdict') not in ('pass', 'revise'):
        raise ValueError('Narrative review verdict must be pass or revise')
    issues = review.get('issues')
    if not isinstance(issues, list) or any(not isinstance(x, str) or not x.strip() for x in issues):
        raise ValueError('Narrative review issues must be a list of actionable text')
    observations = review.get('observations')
    if not isinstance(observations, list):
        raise ValueError('Narrative review needs concrete observations')
    aspects = set()
    for observation in observations:
        if not isinstance(observation, dict) or not isinstance(observation.get('aspect'), str) or observation['aspect'] not in required_aspects:
            raise ValueError('Narrative review observation has an unsupported aspect')
        _indices(observation.get('beat_indices'), beats, 'review observation')
        _text(observation.get('observation'), 'review observation')
        aspects.add(observation['aspect'])
    if aspects != required_aspects:
        raise ValueError('Narrative review must cover audience, payoff, progression, warmth, honesty, and any declared persona')
    if review['verdict'] == 'revise':
        if not issues:
            raise ValueError('Narrative revise verdict needs actionable issues')
        raise ValueError('Narrative review requests revision: ' + '; '.join(issues))
    if issues:
        raise ValueError('Narrative passing review cannot have unresolved issues')
    report['continuity'] = continuity_check(brief, required=continuity_required)
    report.update(host_review_current=True, reviewer=review['reviewer'], observations=len(observations))
    return report
