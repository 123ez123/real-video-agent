"""Natural-length keyword entry and reviewed revision entry for the host Agent.

This schedules real host tool jobs; it does not invent a background reasoning
service or mark generated media as reviewed.
"""
import argparse
from datetime import date
import json
import math
from pathlib import Path

from . import autopilot
from .download_support import write_json
from .iteration_archive import fork_revision, _public, _rewrite
from .channel_voice import video_voice_config as selected_voice_config


def _date(value):
    if not isinstance(value,str):raise ValueError('An ISO date YYYY-MM-DD is required')
    try:parsed=date.fromisoformat(value)
    except ValueError as exc:raise ValueError('An ISO date YYYY-MM-DD is required') from exc
    if parsed.isoformat()!=value:raise ValueError('An ISO date YYYY-MM-DD is required')
    return value


def _path(value,label):
    if not isinstance(value,(str,Path)) or not str(value).strip():raise ValueError(f'{label} path is required')
    try:return Path(value).resolve()
    except (ValueError,OSError) as exc:raise ValueError(f'{label} path is invalid') from exc


def _boolean(value,label):
    if not isinstance(value,bool):raise ValueError(f'{label} must be boolean')


def _new_destination(root, *, allow_empty=False):
    if root.exists() and (not allow_empty or not root.is_dir() or any(root.iterdir())):
        raise ValueError('Destination already contains a project or other files')
    for ancestor in root.parents:
        if ancestor.exists():
            if not ancestor.is_dir():raise ValueError('Destination parent must be a directory')
            break


def _apply_selected_voice(config, voice_config):
    for key in ('voice', 'rate', 'pitch', 'gap_seconds', 'fish_model', 'fish_voice_id'):
        config.pop(key, None)
    config.update(voice_config)


def _json_input(path):
    try:
        value=autopilot.read(path)
        json.dumps(value,allow_nan=False)
        return value
    except (OSError,ValueError) as exc:raise ValueError(f'Invalid or missing revision JSON: {path.name}') from exc


def _revision_inputs(source,dest):
    """Reject malformed copied JSON before archive creation, including public notes."""
    if not source.is_dir():raise ValueError('Parent project does not exist')
    config=_json_input(source/'episode.json')
    if not isinstance(config,dict) or not isinstance(config.get('keywords'),str) or not config['keywords'].strip():
        raise ValueError('Parent episode needs nonempty keywords')
    bank=_json_input(source/'shot-bank.json')
    if not isinstance(bank,dict):raise ValueError('Parent shot bank needs an assets mapping or inspection list')
    assets=autopilot.episode.asset_record_mapping(bank.get('assets'))
    if not assets:raise ValueError('Parent shot bank needs verified asset records')
    inputs={source/name for name in ('episode.json','brief.json','shot-bank.json','research/evidence.json','flow/state.json','rendered/qa.json')}
    if (source/'script.json').exists():inputs.add(source/'script.json')
    inputs.update(p for p in (source/'research').rglob('*.json') if _public(p.relative_to(source)))
    inputs.update(p for p in (source/'voice').glob('*.json') if p.stem.isdecimal())
    for value in assets.values():
        if not isinstance(value,str) or not value:raise ValueError('Parent asset records need project-local paths')
        record=(source/value).resolve()
        if not record.is_relative_to(source):raise ValueError('Parent asset record is outside project')
        inputs.add(record)
    for path in inputs:
        value=_json_input(path)
        try:_rewrite(value,source,dest)
        except (OSError,ValueError) as exc:raise ValueError(f'Invalid revision path in {path.name}') from exc
    return config


def start(project, keywords, as_of_date, *, free_online=False, model_review=True,
          max_duration_seconds=180, target_duration_seconds=None):
    if not isinstance(keywords,str) or not keywords.strip():raise ValueError('Keywords must be a nonempty string')
    as_of_date=_date(as_of_date);_boolean(free_online,'free_online');_boolean(model_review,'model_review')
    if isinstance(max_duration_seconds,bool) or not isinstance(max_duration_seconds,(int,float)) or not math.isfinite(max_duration_seconds) or not 5<=max_duration_seconds<=480:
        raise ValueError('Natural film duration cap must be 5..480 seconds')
    if target_duration_seconds is not None and (isinstance(target_duration_seconds,bool) or not isinstance(target_duration_seconds,(int,float)) or not math.isfinite(target_duration_seconds) or not 30<=target_duration_seconds<=max_duration_seconds):
        raise ValueError('Target duration must be 30 seconds or more and within the cap')
    root=_path(project,'Project');_new_destination(root,allow_empty=True)
    voice_config=selected_voice_config()
    state=autopilot.start(root,keywords.strip(),as_of_date,free_online=free_online,model_review=model_review)
    config=autopilot.read(root/'episode.json')
    config.update(timing_mode='natural',max_duration_seconds=max_duration_seconds,
                  continuity_edit=True,evidence_design='clear',brand='真实素材 · 看懂 AI',
                  require_story_review=True, require_narrative_review=True, require_continuity_review=True,
                  require_audio_review=True)
    _apply_selected_voice(config,voice_config)
    if target_duration_seconds is not None:
        config['target_duration_seconds']=target_duration_seconds
        # The old 24-second per-source ceiling was tuned for a one-minute
        # piece. Longer case explanations need continuous source ranges; this
        # remains an upper bound, never permission to loop or skip shot review.
        config['max_source_seconds']=min(90,max(24,target_duration_seconds/3))
        if target_duration_seconds>90:config['require_chapter_pacing']=True
    config['acquisition_strategy']='evidence_first'
    write_json(root/'episode.json',config)
    return state


def revise(parent, project, *, round_number, objectives, as_of_date, free_online=False):
    as_of_date=_date(as_of_date);_boolean(free_online,'free_online')
    source=_path(parent,'Parent');root=_path(project,'Project');_new_destination(root)
    if source.is_relative_to(root) or root.is_relative_to(source):raise ValueError('Revision projects must not be nested')
    if isinstance(round_number,bool) or not isinstance(round_number,int) or round_number<1:raise ValueError('Round number must be a positive integer')
    if not isinstance(objectives,list) or not objectives or any(not isinstance(x,str) or not x.strip() for x in objectives):
        raise ValueError('Revision needs explicit nonempty objectives')
    objectives=[x.strip() for x in objectives]
    voice_config=selected_voice_config()
    _revision_inputs(source,root)
    try:result=fork_revision(source,root,round_number=round_number,objectives=objectives)
    except (KeyError,TypeError,AttributeError,FileNotFoundError) as exc:raise ValueError(f'Invalid parent revision inputs: {exc}') from exc
    root=Path(result['root']);config=autopilot.read(root/'episode.json')
    _apply_selected_voice(config,voice_config)
    config.update(enforce_iteration_gate=True,require_story_review=True, require_narrative_review=True,
                  require_viewer_review=True,
                  require_continuity_review=True,require_audio_review=True)
    write_json(root/'episode.json',config)
    (root/'flow/jobs').mkdir(parents=True)
    state=dict(schema='keyword-to-film/v1',stage='repair',pending=None,history=[],rounds={},max_rounds=5,
        free_online=free_online,status='running',keywords=config['keywords'],as_of_date=as_of_date,
        host_contract='Active Agent revises evidence-bound inputs and independently reviews the current output',
        repair_issues=[dict(stage='editorial_iteration',objective=x) for x in objectives])
    autopilot.save(root,state,'revision_forked',parent_sha256=result['revision']['parent_output_sha256'],objectives=objectives)
    return autopilot.advance(root)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['start','revise','advance'])
    p.add_argument('project');p.add_argument('--keywords');p.add_argument('--as-of-date');p.add_argument('--parent')
    p.add_argument('--round',type=int);p.add_argument('--objective',action='append');p.add_argument('--general',action='store_true')
    p.add_argument('--free-online',action='store_true');p.add_argument('--max-duration',type=float,default=180,
                  help='Maximum natural film duration in seconds (default: 180; use 480 with --target-duration 480 for an eight-minute opt-in)')
    p.add_argument('--target-duration',type=float)
    a=p.parse_args(argv)
    if a.action=='start':state=start(a.project,a.keywords or '',a.as_of_date,free_online=a.free_online,model_review=not a.general,max_duration_seconds=a.max_duration,target_duration_seconds=a.target_duration)
    elif a.action=='revise':state=revise(a.parent,a.project,round_number=a.round,objectives=a.objective,as_of_date=a.as_of_date,free_online=a.free_online)
    else:state=autopilot.advance(a.project)
    print(json.dumps({k:state.get(k) for k in ('stage','status','pending','output')},ensure_ascii=False,indent=2))
    return 0


if __name__=='__main__':raise SystemExit(main())
