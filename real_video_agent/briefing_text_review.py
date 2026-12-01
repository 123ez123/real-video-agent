"""Non-authorizing cold-read diagnostics. Warnings are review prompts, not scores."""
import re


def review(brief):
    plan, beats = brief['briefing_plan'], brief['beats']
    warnings = []
    director = plan.get('director', {})
    scope = director.get('coverage_scope')
    if not scope:
        warnings.append('Declare coverage_scope: specialist selection is not comprehensive news.')
    declared = director.get('scope_disclosure', '')
    if scope == 'specialist' and (not declared or declared not in beats[0]['text']):
        warnings.append('Disclose specialist scope in the spoken opening.')
    counts = [len(re.sub(r'\s+', '', b['text'])) for b in beats]
    overhead = set(plan['opening_beat_indices']+plan['closing_beat_indices']+
                   [s['overview_beat_index'] for s in plan['stories'] if 'overview_beat_index' in s])
    for story in plan['stories']:
        detail = '\n'.join(beats[i]['text'] for i in story['detail_beat_indices'])
        example = story.get('concrete_example', {})
        if (not example.get('text') or example['text'] not in detail or
            example.get('kind') not in ('reported_observation', 'official_operation', 'hypothetical_check') or
            not example.get('source_ids') or
            not set(example['source_ids']) <= set(story['source_ids'])):
            warnings.append(story['id']+': add a source-bound concrete result/operation, or clearly labelled hypothetical check.')
        for i in story['detail_beat_indices']:
            # Include spoken Chinese quantities, but avoid treating all long text as bad.
            numbers = re.findall(r'\d+(?:\.\d+)?|[一二三四五六七八九十百千万零点]+(?:个|组|到|元|秒|分钟|仓库|任务)|百分之', beats[i]['text'])
            if len(numbers) >= 5:
                warnings.append(f'{story["id"]}: beat {i} has dense quantities; retain decisive result and conditions, move ancillary counts to notes.')
    return {'warnings': warnings, 'spoken_characters': sum(counts),
            'opening_overview_closing_characters':sum(counts[i] for i in overhead),
            'closing_characters':sum(counts[i] for i in plan['closing_beat_indices']),
            'overhead_fraction':round(sum(counts[i] for i in overhead)/max(1,sum(counts)),3),
            'semantic_quality_verified':False,'listening_verified':False,
            'note':'Character ratios are diagnostics, not speaking duration or pass thresholds.'}
