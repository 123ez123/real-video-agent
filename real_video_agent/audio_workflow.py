"""Reviewed, content-led audio entry. Host researches/writes; no video or fake listening."""
import argparse
import asyncio
import json
import math
from pathlib import Path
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
                  require_audio_review=True, published=False, **voice)
    write_json(root/'episode.json', config)
    return {'status':'awaiting_host_research_and_draft', 'project':str(root),
            'required':['brief.json','research/evidence.json',*REVIEW_FILES],
            'contract':'Use fresh sources, current release status, audience-led cases and spoken transitions. '
                       'A host must separately review facts and prose. No length quota. '
                       'Run generate only after current text review; delivery remains awaiting listening.'}


def compile_brief(project):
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


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['start','reviewed','check','generate'])
    p.add_argument('project'); p.add_argument('--keywords'); p.add_argument('--as-of-date')
    p.add_argument('--max-duration',type=float,default=480)
    p.add_argument('--free-online',action='store_true')
    a=p.parse_args(argv)
    if a.action == 'start': result=start(a.project,a.keywords,a.as_of_date,max_duration_seconds=a.max_duration)
    elif a.action == 'reviewed': result=record_text_review(a.project)
    elif a.action == 'check': result=compile_brief(a.project)
    else: result=asyncio.run(generate(a.project,allow_free_online=a.free_online))
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__': main()
