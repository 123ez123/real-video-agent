"""Local, frame-driven Remotion chapter clips; no hosted rendering or TTS."""
from pathlib import Path
import json
import math
import subprocess

from .download_support import digest, write_json
from .render_cache import cached_render

MOTION = Path(__file__).resolve().parents[1] / 'motion'


def normalize_clip(raw,output):
    from .minute_pipeline import run, intermediate_video_options
    run(['ffmpeg','-v','error','-y','-i',raw,'-vf','scale=out_range=tv,format=yuv420p','-r','30',
         '-color_range','tv',*intermediate_video_options(),'-video_track_timescale','15360',output])


def render_title(title, output, *, brand='真实素材 · 看懂 AI', scale=1):
    """Render only a short chapter clip, cached by inputs/code/dependency lock."""
    output=Path(output).resolve();output.parent.mkdir(parents=True,exist_ok=True)
    seconds=title.get('duration_seconds')
    if type(seconds) not in (int,float) or not math.isfinite(seconds) or not 2<=seconds<=5:
        raise ValueError('Chapter animation duration must be 2..5 seconds')
    if type(scale) not in (float,int) or not .25<=scale<=1:raise ValueError('Preview scale must be .25..1')
    if not isinstance(title.get('title'),str) or not 1<=len(title['title'].strip())<=24:
        raise ValueError('Chapter animation needs a concise title')
    props=dict(title=title['title'],kicker=title.get('kicker',''),number=title.get('number',1),brand=brand,frames=round(seconds*30))
    cli=MOTION/'node_modules/@remotion/cli/remotion-cli.js'
    if not cli.exists():raise RuntimeError('Remotion dependency missing: run npm ci in motion/')
    files=[MOTION/'package-lock.json',*sorted((MOTION/'src').glob('**/*.*')),Path(__file__)]
    font=Path('C:/Windows/Fonts/msyh.ttc')
    if font.exists():files.append(font)
    signature=dict(renderer='remotion-chapter/v1',props=props,scale=scale,files={str(p.relative_to(MOTION)) if p.is_relative_to(MOTION) else p.name:digest(p) for p in files})
    props_path=output.with_suffix('.props.json');write_json(props_path,props)
    def execute(_):
        raw=output.with_suffix('.remotion.mp4')
        args=['node',str(cli),'render','src/index.tsx','ChapterTitle',str(raw),f'--props={props_path}',
              '--codec=h264','--pixel-format=yuv420p','--crf=19','--concurrency=2',f'--scale={scale}',
              '--is-production=false']
        result=subprocess.run(args,cwd=MOTION,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=600)
        output.with_suffix('.render.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
        if result.returncode:raise RuntimeError('Remotion chapter render failed: '+result.stderr[-1800:]+result.stdout[-600:])
        # The concat demuxer cannot safely mix Remotion's 1/90000 clock with
        # the pipeline's 1/15360 clock. Normalize this short clip only.
        normalize_clip(raw,output)
    result=cached_render(output,signature,execute)
    if abs(result['duration']-props['frames']/30)>.04:raise ValueError('Chapter animation has wrong rendered duration')
    write_json(output.with_suffix('.motion.json'),dict(**result,props=props,scale=scale,renderer='Remotion',paid_service_used=False))
    return result


def title_audio_checks(project,timing,captions,shots):
    """Validate silent narration holds and current frame identities, not aesthetics."""
    from .minute_voice import read_wav
    windows=timing.get('chapter_title_windows',[])
    if not windows:return {}
    pcm=read_wav(Path(project)/'voice/narration.wav')
    offset=timing.get('start_offset',.35)
    silence=True
    for w in windows:
        lo=round((w['start']-offset)*48000);hi=round((w['end']-offset)*48000)
        silence &= 0<=lo<hi<=len(pcm) and not bool((pcm[lo:hi]!=0).any())
    expected=[(w['before_clause'],w['start_frame'],w['end_frame']) for w in windows]
    actual=[(s['clause'],s['start_frame'],s['end_frame']) for s in shots if s['kind']=='chapter_title']
    return dict(chapter_title_frames_bound=actual==expected,chapter_titles_yield_narration=bool(silence),
                chapter_titles_no_captions=all(max(c['start'],w['start'])>=min(c['end'],w['end'])-1e-6 for c in captions for w in windows))
