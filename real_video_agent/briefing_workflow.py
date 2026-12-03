"""Script-only morning/evening technology briefings, separate from deep dives.

The host researches and writes. Contracts verify order/date/review bindings,
not truth, popularity or storytelling quality. No TTS, video or scheduling.
"""
import argparse
import hashlib
import json
import shutil
from pathlib import Path

from .download_support import digest, write_json
from .editorial_workflow import _date, _new_destination, _path
from .narrative_quality import validate_narrative_quality
from . import script_development


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def start(project, as_of_date, *, edition='morning', window_start=None, visual_first=False):
    day = _date(as_of_date)
    first = _date(window_start or day)
    if edition not in ('morning', 'evening') or first > day:
        raise ValueError('Choose morning/evening and a nonfuture research window')
    root = _path(project, 'Project')
    _new_destination(root, allow_empty=True)
    (root/'research').mkdir(parents=True, exist_ok=True)
    config = dict(schema='reviewed-briefing/v1',
        program_format='multi_item_briefing', production_scope='script_only',
        edition=edition, as_of_date=day, window_start=first,
        minimum_items=5, preferred_items=10, require_script_development=True,
        require_director_contract=True, require_final_edit=True,
        scheduled=False, published=False)
    if visual_first:
        config['editorial_order'] = 'visual-first'
        config['channel'] = 'EZ'
    write_json(root/'episode.json', config)
    return dict(status='awaiting_host_research_and_draft', project=str(root),
        contract=('Inspect sources and lock a shot order before writing. Lead with visible '
                  'evidence, then cover the other stories once and close. ' if visual_first else
                  'Preview all selected stories, explain them in the same order, then close. ') +
                 'At least five reliable independent events; ten or more preferred, no maximum. '
                 'Run briefing_intake for AIHOT latest/hot or use existing receipts. Follow story timelines and search X for original posts, demonstrations and independent discussion. Record dates and gaps. '
                 'Model releases separate official claims, community tests/limits and audience. '
                 'No reliable community test means say so. After fact/cold passes, run an independent '
                 'final edit and re-review changed prose before export or audio handoff. '
                 'No audio, video or timer is created. ' + script_development.OPENING_BRIEF)


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(label+' needs text')


def visual_plan_digest(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def validate_visual_plan(plan):
    if not isinstance(plan, dict) or plan.get('schema') != 'briefing-visual-plan/v1':
        raise ValueError('Record a visual plan before writing')
    stories = plan.get('stories')
    if not isinstance(stories, list) or len(stories) < 5 or any(not isinstance(s, dict) for s in stories):
        raise ValueError('Visual plan needs at least five selected stories in screen order')
    for index, story in enumerate(stories):
        _text(story.get('id'), 'Visual story ID')
        _text(story.get('selection_reason'), 'Visual selection reason')
        shots = story.get('shots')
        if not isinstance(shots, list) or not shots or any(not isinstance(s, dict) for s in shots):
            raise ValueError('Visual story needs ordered shots')
        for shot in shots:
            for field in ('source_id', 'locator', 'visible_result', 'claim_supported'):
                _text(shot.get(field), 'Shot '+field)
            if shot.get('kind') not in ('source_footage', 'source_document', 'editorial_explainer'):
                raise ValueError('Separate source visuals from editorial explanation')
        if index == 0 and shots[0]['kind'] == 'editorial_explainer':
            raise ValueError('Lead with a source visual before editorial explanation')
    if len({story['id'] for story in stories}) != len(stories):
        raise ValueError('Visual plan needs unique stories')


def plan_visuals(project, proposed_plan):
    root = Path(project).resolve()
    config = read(root/'episode.json')
    if config.get('editorial_order') != 'visual-first':
        raise ValueError('Start a visual-first briefing before planning shots')
    if 'visual_plan' not in config and (root/'brief.json').exists():
        raise ValueError('Record the initial visual plan before writing the narration brief')
    validate_visual_plan(proposed_plan)
    config['visual_plan'] = proposed_plan
    write_json(root/'episode.json', config)
    return dict(status='visual_plan_recorded', visual_plan_sha256=visual_plan_digest(proposed_plan))


def validate(config, brief, evidence):
    if config.get('schema') != 'reviewed-briefing/v1' or config.get('production_scope') != 'script_only':
        raise ValueError('Use the separate script-only briefing entry')
    if config.get('require_script_development') is not True:
        raise ValueError('Briefings require independent writing reviews')
    day, first = _date(config.get('as_of_date')), _date(config.get('window_start'))
    if first > day:
        raise ValueError('Invalid research window')
    plan, beats = brief.get('briefing_plan'), brief.get('beats')
    if (not isinstance(plan, dict) or plan.get('schema') != 'briefing-plan/v1'
            or not isinstance(beats, list) or not beats):
        raise ValueError('Briefing plan and beats are required')
    stories = plan.get('stories')
    if not isinstance(stories, list) or len(stories) < 5:
        raise ValueError('Fewer than five verified stories: preserve research, do not pad a program')
    if len(stories) < 10:
        _text(plan.get('shortfall_note'), 'Under-ten selection explanation')
    visual_first = config.get('editorial_order') == 'visual-first'
    if visual_first:
        shot_plan = config.get('visual_plan')
        validate_visual_plan(shot_plan)
        if plan.get('visual_plan_sha256') != visual_plan_digest(shot_plan):
            raise ValueError('Narration must bind the current visual plan')
        if [item['id'] for item in shot_plan['stories']] != [story.get('id') for story in stories if isinstance(story, dict)]:
            raise ValueError('Narration must follow the selected visual story order')
        lead_source = shot_plan['stories'][0]['shots'][0]['source_id']
        if lead_source not in beats[0].get('source_ids', []):
            raise ValueError('Opening must cite the leading source visual')
    if plan.get('opening_beat_indices') != [0] or plan.get('closing_beat_indices') != [len(beats)-1]:
        raise ValueError('Declare a separate opening and final closing')
    cursor = 1 if visual_first else 1+len(stories)
    ids = set()
    for n, story in enumerate(stories):
        if not isinstance(story, dict):
            raise ValueError('Story must be an object')
        for k in ('id', 'headline', 'date_basis', 'event_date_note', 'selection_reason'):
            _text(story.get(k), 'Story '+k)
        if story['id'] in ids:
            raise ValueError('Duplicate event identity; do not count reposts as new stories')
        ids.add(story['id'])
        publication = _date(story.get('publication_date'))
        if not first <= publication <= day:
            raise ValueError('Story publication date must be inside the disclosed window')
        event = story.get('event_date')
        if event is not None and _date(event) > day:
            raise ValueError('Do not present a future event as already happened')
        sources = story.get('source_ids')
        if not isinstance(sources, list) or not sources or any(s not in evidence for s in sources):
            raise ValueError('Story needs known sources')
        if visual_first:
            if 'overview_beat_index' in story:
                raise ValueError('Visual-first stories appear once, in the shot order')
            if any(shot['source_id'] not in sources for shot in shot_plan['stories'][n]['shots']):
                raise ValueError('Visual shots must cite their selected story sources')
        elif type(story.get('overview_beat_index')) is not int or story['overview_beat_index'] != n+1:
            raise ValueError('Overview must cover every story in selected order')
        indices = story.get('detail_beat_indices')
        if (not isinstance(indices, list) or not indices or any(type(i) is not int for i in indices)
                or indices != list(range(cursor, cursor+len(indices))) or indices[-1] >= len(beats)-1):
            raise ValueError('Detailed stories must follow the selected order without gaps')
        for index in indices if visual_first else [n+1, *indices]:
            if not set(beats[index].get('source_ids', [])).intersection(sources):
                raise ValueError('Overview/detail must cite its own story evidence')
        cursor += len(indices)
        if type(story.get('is_model_release')) is not bool:
            raise ValueError('Declare model-release applicability honestly')
        if story['is_model_release']:
            context = story.get('model_context')
            if not isinstance(context, dict):
                raise ValueError('Model release needs official/community/audience context')
            for k in ('released_what', 'official_claims', 'suitable_audience', 'community_limits'):
                _text(context.get(k), 'Model '+k)
            if context.get('community_test_status') not in ('available', 'not_found'):
                raise ValueError('State whether reliable community tests were found')
            refs = context.get('community_source_ids')
            if not isinstance(refs, list) or any(s not in evidence for s in refs):
                raise ValueError('Invalid community evidence references')
            if context['community_test_status'] == 'available' and not refs:
                raise ValueError('Community test claims need actual sources')
            if context['community_test_status'] == 'available':
                _text(context.get('community_findings'), 'Actual community test findings')
                detail_sources = {sid for i in indices for sid in beats[i].get('source_ids', [])}
                if not set(refs) <= set(sources) or not set(refs) <= detail_sources:
                    raise ValueError('Community tests must belong to this story and its detailed narration')
            if context['community_test_status'] == 'not_found' and refs:
                raise ValueError('Do not mark unavailable tests as sourced')
    if cursor != len(beats)-1:
        raise ValueError('Every beat must belong to opening, overview, details or closing')
    if config.get('require_director_contract') or 'director' in plan:
        from .briefing_director import validate as validate_director
        validate_director(brief, evidence)
    return dict(stories=len(stories), preferred_minimum_met=len(stories)>=10,
                semantic_quality_verified_by_program=False, dates_verified_by_program=False)


def check(project, *, require_pass=False):
    root = Path(project).resolve()
    config, brief, evidence = (read(root/n) for n in ('episode.json','brief.json','research/evidence.json'))
    report = validate(config, brief, evidence)
    if config.get('channel') == 'EZ':
        from .briefing_recut import check_brand
        check_brand('\n'.join(beat['text'] for beat in brief['beats']))
    from .briefing_text_review import review as review_text
    report['text_diagnostics'] = review_text(brief)
    report['writing'] = script_development.check(root, require_pass=require_pass)
    report['narrative'] = validate_narrative_quality(brief, evidence, required=True,
        continuity_required=True, require_review=require_pass)
    report.update(production_scope='script_only', audio_generated=False, video_generated=False, scheduled=False)
    return report


INPUTS = ('episode.json','brief.json','research/evidence.json','research/writing-plan.json',
          'research/writing-review-fact.json','research/writing-review-cold.json')


FINAL_INPUTS = ('research/final-edit-request.json', 'research/final-edit-review.json')

def final_inputs(root):
    config = read(root/'episode.json')
    return FINAL_INPUTS if config.get('require_final_edit') or any((root/n).exists() for n in FINAL_INPUTS) else ()

def input_hashes(root):
    return {name:digest(root/name) for name in (*INPUTS, *final_inputs(root))}


def assert_inputs(root, hashes):
    try:
        unchanged = input_hashes(root) == hashes
    except (OSError, ValueError, TypeError):
        unchanged = False
    if not unchanged:
        write_json(root/'research/script-delivery.json', {'status':'inputs_changed_during_compile'})
        raise ValueError('Reviewed briefing inputs changed; review the current revision again')


def compile_script(project):
    root = Path(project).resolve()
    hashes = input_hashes(root)
    report = check(root, require_pass=True)
    assert_inputs(root, hashes)
    brief, config, evidence = (read(root/n) for n in ('brief.json','episode.json','research/evidence.json'))
    spoken = '\n\n'.join(b['text'] for b in brief['beats'])+'\n'
    assert_inputs(root, hashes)
    (root/'recording-script.txt').write_text(spoken, encoding='utf-8')
    dates = '\n'.join(f"- {s['headline']}：发布 {s['publication_date']}；事件 {s.get('event_date') or '未单列'}。{s['event_date_note']}" for s in brief['briefing_plan']['stories'])
    sources = '\n'.join(f"- [{s.get('author', sid)}]({s['url']})" for sid,s in evidence.items())
    stories = brief['briefing_plan']['stories']
    reading = brief['beats'][0]['text']
    if config.get('editorial_order') != 'visual-first':
        reading += '\n\n## 要点总览\n\n'
        reading += '\n'.join(f"{i+1}. {brief['beats'][s['overview_beat_index']]['text']}" for i,s in enumerate(stories))
    reading += '\n\n## 逐条解读\n'
    for i, story in enumerate(stories):
        reading += f"\n### {i+1}. {story['headline']}（发布记录：{story['publication_date']}）\n\n"
        reading += '\n\n'.join(brief['beats'][j]['text'] for j in story['detail_beat_indices'])+'\n'
    reading += '\n## 结尾\n\n'+brief['beats'][-1]['text']+'\n'
    (root/'script.md').write_text('# '+brief['title']+'\n\n核验日期：'+config['as_of_date']+
        '；消息窗口：'+config['window_start']+' 至 '+config['as_of_date']+'\n\n'+reading+
        '\n## 日期与来源（不朗读）\n\n'+dates+'\n\n'+sources+'\n', encoding='utf-8')
    assert_inputs(root, hashes)
    report.update(status='reviewed_script_ready', script_sha256=digest(root/'script.md'),
                  inputs=hashes, actual_listening_verified=False, user_approved=False)
    write_json(root/'research/script-delivery.json', report)
    return report


def prepare_audio(project, destination):
    """Copy an approved script into the normal audio workflow, without TTS.

    Credential and synthesis authorization belong to the caller. The immutable
    input copies keep the actual independent review fingerprints valid.
    """
    from . import audio_workflow
    source = Path(project).resolve()
    target = _path(destination, 'Audio destination')
    if source == target or source.is_relative_to(target) or target.is_relative_to(source):
        raise ValueError('Use a separate nonnested audio project')
    hashes = input_hashes(source)
    check(source, require_pass=True)
    assert_inputs(source, hashes)
    config = read(source/'episode.json')
    names = ('brief.json', 'research/evidence.json', 'research/writing-plan.json',
                 'research/writing-review-fact.json', 'research/writing-review-cold.json',
                 *audio_workflow.REVIEW_FILES, *final_inputs(source))
    for name in names:
        if not (source/name).is_file():
            raise ValueError('Missing reviewed audio input: '+name)
    copied_hashes = {name:digest(source/name) for name in names}
    audio_workflow.start(target, read(source/'brief.json')['title'], config['as_of_date'])
    for name in names:
        shutil.copyfile(source/name, target/name)
    assert_inputs(source, hashes)
    if any(digest(target/name) != value for name,value in copied_hashes.items()):
        raise ValueError('Audio handoff inputs changed while copying; do not synthesize')
    audio_config = audio_workflow.read(target/'episode.json')
    audio_config.update(program_format='multi_item_briefing', briefing_source_config=config)
    if final_inputs(source):
        audio_config['require_final_edit'] = True
    write_json(target/'episode.json', audio_config)
    audio_workflow.record_text_review(target)
    audio_workflow.compile_brief(target)
    write_json(target/'research/briefing-origin.json', dict(source_project=str(source),
        source_brief_sha256=digest(source/'brief.json'), copied_brief_sha256=digest(target/'brief.json'),
        audio_generated=False, actual_listening_verified=False))
    return dict(status='approved_text_prepared_for_authorized_audio', project=str(target),
                audio_generated=False, video_generated=False, scheduled=False)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=['start','plan-visuals','check','compile','prepare-audio','recut-picture','verify-recut']); p.add_argument('project')
    p.add_argument('destination', nargs='?')
    p.add_argument('--as-of-date'); p.add_argument('--window-start')
    p.add_argument('--edition', choices=['morning','evening'], default='morning')
    p.add_argument('--visual-first', action='store_true')
    a=p.parse_args(argv)
    if a.action=='start': result=start(a.project,a.as_of_date,edition=a.edition,window_start=a.window_start,visual_first=a.visual_first)
    elif a.action=='plan-visuals':
        if not a.destination:p.error('plan-visuals requires the visual plan JSON path')
        result=plan_visuals(a.project,read(a.destination))
    elif a.action=='verify-recut':
        if not a.destination:p.error('verify-recut requires the rendered MP4 path')
        from .briefing_recut import verify
        result=verify(a.project,a.destination)
    elif a.action=='recut-picture':
        if not a.destination:p.error('recut-picture requires a new output MP4 path')
        from .briefing_recut import render
        result=render(a.project,a.destination)
    elif a.action=='compile': result=compile_script(a.project)
    elif a.action=='prepare-audio':
        if not a.destination:p.error('prepare-audio requires a destination')
        result=prepare_audio(a.project,a.destination)
    else: result=check(a.project)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__=='__main__': main()
