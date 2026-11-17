"""Evidence-bound director contract; structural checks are NOT fact verification."""
from urllib.parse import urlparse


def text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('Director requires '+name)


def refs(values, allowed):
    if not isinstance(values, list) or not values or any(x not in allowed for x in values):
        raise ValueError('Director requires traceable story evidence')


def validate(brief, evidence):
    plan = brief['briefing_plan']
    director = plan.get('director', {})
    for k in ('audience_question', 'throughline', 'ordering_reason', 'closing_payoff'):
        text(director.get(k), k)
    for story in plan['stories']:
        d = story.get('decision', {})
        for k in ('conclusion', 'suitable_for', 'not_established', 'next_action', 'depth_reason'):
            text(d.get(k), k)
        if d.get('basis') not in ('official_claim', 'attributed_test', 'editorial_inference'):
            raise ValueError('Label conclusion basis; never invent a personal test')
        refs(d.get('source_ids'), story['source_ids'])
        details = [brief['beats'][i] for i in story['detail_beat_indices']]
        narrated = '\n'.join(b['text'] for b in details)
        if d['conclusion'] not in narrated or d['suitable_for'] not in narrated:
            raise ValueError('Conclusion and audience must actually appear in narration')
        refs(d['source_ids'], {s for b in details for s in b.get('source_ids', [])})
        text(story.get('transition'), 'transition (honest contrast/parallel is valid)')
        if story['transition'] not in narrated:
            raise ValueError('Transition must appear in narration')
        tests = story.get('community_tests', [])
        if not isinstance(tests, list):
            raise ValueError('community_tests must be a list')
        expected = story.get('model_context', {}).get('community_test_status')
        if expected == 'available' and not tests:
            raise ValueError('Available community tests need conditions and attribution')
        if expected == 'not_found' and tests:
            raise ValueError('Unavailable tests cannot contain claimed results')
        if d['basis'] == 'attributed_test' and not tests:
            raise ValueError('Test conclusion needs attributed test')
        for test in tests:
            refs([test.get('source_id')], story['source_ids'])
            for k in ('author', 'model_version', 'task_input', 'observed_result', 'conditions', 'limitations'):
                text(test.get(k), 'test '+k)
        visual = story.get('visual_evidence', {})
        if visual.get('mode') not in ('source_footage', 'explainer_mg'):
            raise ValueError('Choose footage first, or a justified explainer')
        text(visual.get('reason'), 'visual reason')
        if visual['mode'] == 'source_footage':
            refs([visual.get('source_id')], story['source_ids'])
            for k in ('original_url', 'creator', 'original_vs_repost', 'locator', 'claim_supported', 'match_observation', 'rights_status'):
                text(visual.get(k), 'visual '+k)
            if urlparse(visual['original_url']).scheme not in ('http', 'https'):
                raise ValueError('Footage needs an original web source')
            if visual.get('match_status') not in ('verified', 'candidate'):
                raise ValueError('Separate confirmed and candidate provenance')
    return {'structural_checks_passed': True, 'semantic_truth_verified': False,
            'footage_rights_granted': False, 'continuous_av_review': False}
