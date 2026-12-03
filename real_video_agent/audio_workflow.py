"""Reviewed, content-led audio entry. Host researches/writes; no video or fake listening."""
import argparse
import asyncio
import json
import math
from pathlib import Path
import shutil
import subprocess
import wave

import numpy as np

from .download_support import digest, write_json
from .editorial_workflow import _date, _new_destination, _path
from .editorial_gates import audio_packet
from .fish_voice import voice_options
from .minute_voice import prepare, resolve_prosody, resolve_timing
from .narrative_quality import validate_narrative_quality
from .voice_selection import selected_voice_config
from .autopilot import AUDIENCE_EDITORIAL_CONTRACT
from .editorial_gates import audio_packet, AUDIO_INPUTS

REVIEW_FILES = ('research/audience-questions.md', 'research/fact-check.md',
                'research/editorial-review.md')
INPUT_FILES = ('episode.json', 'brief.json', 'research/evidence.json', *REVIEW_FILES)


def record_text_review(project):
    """Host calls this after actual self-review; hashes are not semantic approval."""
    root=Path(project).resolve()
    for name in REVIEW_FILES:
        if not (root/name).is_file() or not (root/name).read_text(encoding='utf-8-sig').strip():
            raise ValueError(f'Missing host review artifact: {name}')
    brief=read(root/'brief.json')
    validate_narrative_quality(brief,read(root/'research/evidence.json'),required=True,continuity_required=True)
    signoff={'reviewer':brief['narrative_review']['reviewer'],
             'inputs':{name:digest(root/name) for name in INPUT_FILES},
             'scope':'Host text review recorded; not independent or audio listening approval'}
    write_json(root/'research/text-review-binding.json',signoff)
    return signoff


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def start(project, keywords, as_of_date, *, max_duration_seconds=480):
    """A ceiling is a resource bound, never a length target or filler quota."""
    if not isinstance(keywords, str) or not keywords.strip():
        raise ValueError('Keywords must be nonempty')
    date = _date(as_of_date)
    if (type(max_duration_seconds) not in (int, float) or
            not math.isfinite(max_duration_seconds) or not 5 <= max_duration_seconds <= 480):
        raise ValueError('Audio resource cap must be 5..480 seconds')
    voice = selected_voice_config()
    root = _path(project, 'Project')
    _new_destination(root, allow_empty=True)
    (root/'research').mkdir(parents=True, exist_ok=True)
    config = dict(schema='reviewed-audio/v1', scope='audio_only', keywords=keywords.strip(),
                  as_of_date=date, timing_mode='natural', max_duration_seconds=max_duration_seconds,
                  require_narrative_review=True, require_continuity_review=True,
                  require_audio_review=True, require_story_review=True, require_script_development=True, published=False, **voice)
    write_json(root/'episode.json', config)
    return {'status':'awaiting_host_research_and_draft', 'project':str(root),
            'required':['brief.json','research/evidence.json',*REVIEW_FILES],
            'contract':'Use fresh sources, current release status, audience-led cases and spoken transitions. '
                       'A host must separately review facts and prose. No length quota. '
                       'Run generate only after current text review; delivery remains awaiting listening. '
                       + AUDIENCE_EDITORIAL_CONTRACT}


def compile_brief(project, *, validate_only=False):
    root = Path(project).resolve()
    config = read(root/'episode.json')
    if config.get('schema') != 'reviewed-audio/v1' or config.get('scope') != 'audio_only':
        raise ValueError('Use audio_workflow start for a reviewed audio project')
    if config.get('timing_mode') != 'natural' or any(config.get(k) is not True for k in
            ('require_narrative_review','require_continuity_review','require_audio_review')):
        raise ValueError('Audio workflow requires natural timing and all editorial gates')
    for name in REVIEW_FILES:
        if not (root/name).is_file() or not (root/name).read_text(encoding='utf-8-sig').strip():
            raise ValueError(f'Missing host review artifact: {name}')
    brief, evidence = read(root/'brief.json'), read(root/'research/evidence.json')
    if config.get('program_format') == 'multi_item_briefing' or 'briefing_plan' in brief:
        from .briefing_workflow import validate as validate_briefing
        validate_briefing(config.get('briefing_source_config', {}), brief, evidence)
    from .script_development import require_current_reviews
    require_current_reviews(root,config)
    from .story_review import check_brief
    check_brief(config, brief, evidence)
    report = validate_narrative_quality(brief, evidence, required=True, continuity_required=True)
    binding=root/'research/text-review-binding.json'
    if not binding.is_file() or read(binding).get('inputs') != {name:digest(root/name) for name in INPUT_FILES}:
        raise ValueError('Text review binding missing or stale; host must review and record current inputs')
    if config.get('voice_provider') != 'fish':
        raise ValueError('Audio workflow requires the selected Fish provider')
    model, voice_id = voice_options(config)
    beats = brief['beats']
    script = dict(voice_provider='fish', fish_model=model, fish_voice_id=voice_id,
                  voice_profile='expressive_natural', title=brief['title'],
                  clauses=[b['text'] for b in beats],
                  prosody=[b.get('delivery', 'hook' if i == 0 else 'verdict' if i == len(beats)-1 else 'evidence')
                           for i,b in enumerate(beats)],
                  timing_mode='natural', max_duration_seconds=config['max_duration_seconds'],
                  end_hold_seconds=0, pauses_after=[0]*len(beats))
    resolve_prosody(script)
    resolve_timing(script)
    if validate_only:return script
    write_json(root/'script.json', script)
    write_json(root/'research/narrative-check.json', report)
    text = '\n\n'.join(script['clauses'])+'\n'
    (root/'recording-script.txt').write_text(text, encoding='utf-8')
    links = '\n'.join(f'- [{sid} · {s.get("author", "来源")}]({s["url"]})' for sid,s in evidence.items())
    (root/'script.md').write_text('# '+script['title']+'\n\n核验日：'+config['as_of_date']+
                                '\n\n'+text+'\n## 来源（不朗读）\n\n'+links+'\n', encoding='utf-8')
    return {name:digest(root/name) for name in (*INPUT_FILES, 'script.json')}


async def generate(project, *, allow_free_online=False):
    if not allow_free_online:
        raise ValueError('Explicit --free-online is required before online synthesis')
    root = Path(project).resolve()
    inputs = compile_brief(root)
    write_json(root/'research/audio-state.json', {'status':'generating', 'inputs':inputs})
    try:
        timing = await prepare(root, allow_free_online=True)
    except Exception as exc:
        state = {'status':'synthesis_failed', 'inputs':inputs, 'error_type':type(exc).__name__}
        # Provider errors are sanitized by fish_voice; never persist arbitrary exception bodies.
        if hasattr(exc,'category'): state['failure_category'] = exc.category
        history = root/'research/synthesis-attempts.json'
        attempts = read(history) if history.exists() else []
        attempts.append(state)
        write_json(history, attempts)
        write_json(root/'research/audio-state.json', state)
        raise
    if any(digest(root/name) != value for name,value in inputs.items()):
        write_json(root/'research/audio-state.json', {'status':'inputs_changed_during_synthesis'})
        raise ValueError('Editorial inputs changed during synthesis; review again before delivery')
    if timing['tempo_ratio'] != 1.0:
        raise ValueError('Audio-only narration must not be retimed')
    packet = audio_packet(root)
    wav = root/'voice/narration.wav'
    out = root/'delivery'; out.mkdir(exist_ok=True)
    mp3 = out/'narration.mp3'
    subprocess.run(['ffmpeg','-v','error','-y','-i',str(wav),'-codec:a','libmp3lame','-q:a','2',str(mp3)],
                   check=True,capture_output=True)
    subprocess.run(['ffmpeg','-v','error','-i',str(mp3),'-f','null','-'],check=True,capture_output=True)
    with wave.open(str(wav),'rb') as f:
        if f.getsampwidth() != 2: raise ValueError('Expected 16-bit PCM narration')
        samples = np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').astype(np.int32)
    report = dict(status='awaiting_user_listening_review', seconds=packet['audio_seconds'],
                  mp3_bytes=mp3.stat().st_size, mp3_sha256=digest(mp3), wav_sha256=digest(wav),
                  tempo_ratio=1.0, full_mp3_decode='passed', peak_sample=int(np.abs(samples).max()),
                  clipped_samples=int(np.count_nonzero((samples >= 32767) | (samples <= -32768))),
                  actual_listening_verified=False, video_rendered=False, inputs=inputs,
                  audio_file=str(mp3), editorial_checks='Host semantic review plus machine binding checks')
    write_json(root/'research/audio-review-request.json', packet)
    write_json(root/'research/delivery.json', report)
    write_json(root/'research/audio-state.json', report)
    return report


def promote(source, project, *, user_acceptance, as_of_date=None, max_duration_seconds=None):
    """Fork approved speech into footage research without changing any speech bytes."""
    from . import autopilot
    if not isinstance(user_acceptance,str) or not user_acceptance.strip():
        raise ValueError('Promotion requires the user acceptance text')
    source=Path(source).resolve(); root=Path(project).resolve()
    if not source.is_dir(): raise ValueError('Audio source project does not exist')
    if source==root or source.is_relative_to(root) or root.is_relative_to(source):
        raise ValueError('Audio and video projects must not be nested')
    _new_destination(root,allow_empty=True)
    config=read(source/'episode.json')
    if config.get('schema')!='reviewed-audio/v1' or config.get('scope')!='audio_only':
        raise ValueError('Promotion requires a reviewed audio project')
    packet=audio_packet(source)
    script,brief,evidence=(read(source/name) for name in ('script.json','brief.json','research/evidence.json'))
    timing=read(source/'voice/timing.json'); beats=brief.get('beats'); clauses=script.get('clauses')
    if (not isinstance(evidence,dict) or not evidence or not isinstance(beats,list) or not isinstance(clauses,list)
        or len(beats)!=len(clauses) or len(clauses)!=len(timing.get('clauses',[]))
        or [b.get('text') for b in beats]!=clauses or [c.get('text') for c in timing['clauses']]!=clauses):
        raise ValueError('Brief, script and measured audio clauses must match exactly')
    duration=timing.get('retiming',{}).get('total_duration_seconds')
    if not isinstance(duration,(int,float)) or not math.isfinite(duration) or duration<=0:
        raise ValueError('Measured audio duration is missing')
    cap=max_duration_seconds if max_duration_seconds is not None else max(240,math.ceil(duration))
    if isinstance(cap,bool) or not isinstance(cap,(int,float)) or not math.isfinite(cap) or cap<duration or cap>480:
        raise ValueError('Video duration cap must contain unchanged narration and be at most 480 seconds')
    day=_date(as_of_date or config.get('as_of_date'))
    for rel in (*AUDIO_INPUTS,'voice/narration-raw.wav'):
        if rel.endswith('raw.wav') and not (source/rel).exists(): continue
        if not (source/rel).is_file(): raise ValueError(f'Missing audio promotion input: {rel}')
    root.mkdir(parents=True,exist_ok=True)
    for name in ('script.json','voice/timing.json','voice/narration.wav','voice/narration-raw.wav','brief.json','research/evidence.json'):
        src=source/name
        if src.exists():
            dst=root/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst)
    promoted=dict(brief)
    promoted.setdefault('label',promoted.get('title','视频章节'))
    for beat in promoted['beats']:
        beat.setdefault('tags',list(beat.get('source_ids',[])))
        beat.setdefault('headline','');beat.setdefault('phase','证据')
    write_json(root/'brief.json',promoted)
    ids=list(dict.fromkeys(sid for beat in beats for sid in beat.get('source_ids',[])))
    write_json(root/'research/audio-source-map.json',evidence)
    video_config=dict(keywords=config.get('keywords',brief.get('title','')),duration=duration,
        target_duration_seconds=duration,
        max_duration_seconds=cap,max_shot_seconds=2.2,max_card_seconds=2.4,max_source_seconds=24,
        timing_mode='natural',continuity_edit=True,evidence_design='clear',acquisition_strategy='evidence_first',
        require_audio_review=True,audio_promoted=True,require_narrative_review=False,
        require_continuity_review=False,published=False,free_online=False,as_of_date=day)
    write_json(root/'episode.json',video_config)
    write_json(root/'research/promotion.json',dict(schema='approved-audio-video-promotion/v1',
        source_project=str(source),audio_packet_sha256=packet['sha256'],audio_input_sha256=packet['inputs'],
        measured_duration_seconds=duration,source_ids=ids,speech_immutable=True,tts_skipped=True,
        channel=config.get('briefing_source_config',{}).get('channel'),
        requires_continuous_motion_policy=config.get('program_format')=='multi_item_briefing'))
    write_json(root/'research/audio-review.json',dict(sha256=packet['sha256'],reviewer='user',verdict='pass',
        issues=[],listening_method='user_acceptance',user_acceptance=True,
        approval_note=user_acceptance.strip(),approval_scope='Use the bound narration for video promotion'))
    state=dict(schema='keyword-to-film/v1',stage='research',pending=None,history=[],rounds={},max_rounds=5,
        free_online=False,status='running',keywords=video_config['keywords'],as_of_date=day,
        host_contract='Enrich approved narration sources and add visual evidence; do not rewrite or synthesize narration')
    (root/'flow/jobs').mkdir(parents=True,exist_ok=True)
    autopilot.save(root,state,'promoted_from_approved_audio',source=str(source),audio_packet_sha256=packet['sha256'])
    return autopilot.advance(root)


DRAFT_INPUTS=tuple(dict.fromkeys((*INPUT_FILES,*AUDIO_INPUTS,'research/text-review-binding.json',
    'research/writing-plan.json','research/writing-review-fact.json','research/writing-review-cold.json')))


def _draft_paths(root):
    for name in DRAFT_INPUTS:
        path=root/name
        if not path.resolve().is_relative_to(root) or any(p.is_symlink() for p in (path,*path.parents)):
            raise ValueError('Unsafe draft input path')
    return {name:digest(root/name) for name in DRAFT_INPUTS}


def _draft_audio(root):
    if read(root/'episode.json').get('require_script_development') is not True:
        raise ValueError('Private draft requires current independent script reviews')
    expected=compile_brief(root,validate_only=True)
    if expected!=read(root/'script.json'):raise ValueError('Compiled audio script differs from reviewed text')
    packet=audio_packet(root); timing=read(root/'voice/timing.json')
    if timing.get('tempo_ratio')!=1 or [c.get('text') for c in timing.get('clauses',[])]!=expected['clauses']:
        raise ValueError('Private draft timing differs from reviewed script')
    return packet


def validate_production_authorization(project):
    root=Path(project).resolve();path=root/'research/production-authorization.json'
    if path.is_symlink() or not path.resolve().is_relative_to(root):raise ValueError('Unsafe production authorization path')
    authorization_hash=digest(path)
    auth=read(path)
    if (auth.get('schema')!='private-video-production-authorization/v1' or auth.get('scope')!='private-draft-render'
            or auth.get('actual_listening_verified') is not False or auth.get('user_audio_acceptance') is not False
            or not isinstance(auth.get('production_authorization'),str) or not auth['production_authorization'].strip()):
        raise ValueError('Invalid private production authorization scope')
    hashes=_draft_paths(root)
    if auth.get('inputs')!=hashes:raise ValueError('Private production authorization stale')
    packet=_draft_audio(root)
    if auth.get('audio_packet_sha256')!=packet['sha256'] or auth.get('audio_input_sha256')!=packet['inputs']:
        raise ValueError('Private production audio binding stale')
    if _draft_paths(root)!=hashes:raise ValueError('Private inputs changed during validation')
    if digest(path)!=authorization_hash:raise ValueError('Private authorization changed during validation')
    return packet,dict(hashes,**{'research/production-authorization.json':authorization_hash})


def prepare_video_draft(source, project, *, production_authorization):
    if not isinstance(production_authorization,str) or not production_authorization.strip():
        raise ValueError('Actual private production authorization required')
    source=Path(source).resolve();root=Path(project).resolve()
    if source==root or source.is_relative_to(root) or root.is_relative_to(source):
        raise ValueError('Audio and draft projects must not be nested')
    _new_destination(root,allow_empty=True)
    hashes=_draft_paths(source);packet=_draft_audio(source)
    if _draft_paths(source)!=hashes:raise ValueError('Draft source changed during validation')
    root.mkdir(parents=True,exist_ok=True)
    for name in DRAFT_INPUTS:
        dest=root/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source/name,dest)
    if _draft_paths(source)!=hashes or _draft_paths(root)!=hashes:raise ValueError('Draft source changed during copy')
    auth=dict(schema='private-video-production-authorization/v1',scope='private-draft-render',
        production_authorization=production_authorization.strip(),inputs=hashes,
        audio_packet_sha256=packet['sha256'],audio_input_sha256=packet['inputs'],
        actual_listening_verified=False,user_audio_acceptance=False,
        channel=read(source/'episode.json').get('briefing_source_config',{}).get('channel'),
        requires_continuous_motion_policy=read(source/'episode.json').get('program_format')=='multi_item_briefing',
        formal_film_complete=False,published=False,scheduled=False)
    write_json(root/'research/production-authorization.json',auth)
    validate_production_authorization(root)
    return dict(status='private_draft_ready_for_visual_planning',project=str(root),
        scope=auth['scope'],actual_listening_verified=False,user_audio_acceptance=False,
        channel=read(source/'episode.json').get('briefing_source_config',{}).get('channel'),
        requires_continuous_motion_policy=read(source/'episode.json').get('program_format')=='multi_item_briefing',
        formal_film_complete=False,published=False,scheduled=False)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['start','reviewed','check','generate','promote','prepare-video-draft'])
    p.add_argument('project'); p.add_argument('destination',nargs='?'); p.add_argument('--keywords'); p.add_argument('--as-of-date')
    p.add_argument('--production-authorization',help='Actual delegation for private draft production, not listening approval')
    p.add_argument('--user-acceptance',help='Exact user text authorizing promotion of the currently bound audio')
    p.add_argument('--max-duration',type=float,default=480)
    p.add_argument('--free-online',action='store_true')
    a=p.parse_args(argv)
    if a.action == 'start': result=start(a.project,a.keywords,a.as_of_date,max_duration_seconds=a.max_duration)
    elif a.action == 'reviewed': result=record_text_review(a.project)
    elif a.action == 'check': result=compile_brief(a.project)
    elif a.action=='prepare-video-draft':
        if not a.destination:p.error('prepare-video-draft requires SOURCE DESTINATION')
        result=prepare_video_draft(a.project,a.destination,production_authorization=a.production_authorization)
    elif a.action=='promote':
        if not a.destination:p.error('promote requires SOURCE DESTINATION')
        result=promote(a.project,a.destination,user_acceptance=a.user_acceptance,as_of_date=a.as_of_date)
    else: result=asyncio.run(generate(a.project,allow_free_online=a.free_online))
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__': main()
