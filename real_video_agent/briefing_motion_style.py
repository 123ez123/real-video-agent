"""Opt-in Remotion style audition and conservative motion diagnostics."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import uuid
import numpy as np
from .briefing_preview import sha
MOTION=Path(__file__).resolve().parents[1]/'motion'

def metrics(frames, *, sample_fps=4, subtitle_top=.88):
    """Conservative visible-motion alarms, not semantic or aesthetic approval."""
    a=np.asarray(frames,dtype=np.float32)
    if a.ndim!=4 or a.shape[-1]!=3 or len(a)<3:raise ValueError('RGB temporal samples required')
    a=a[:,:max(1,int(a.shape[1]*subtitle_top))]
    delta=np.abs(np.diff(a,axis=0)).mean(axis=(1,2,3))
    luma=a.mean(axis=(1,2,3));flash=np.abs(np.diff(luma))
    frozen=0;longest=0
    for value in delta:
        frozen=frozen+1 if value<.12 else 0;longest=max(longest,frozen)
    window=max(1,round(sample_fps*.5));quiet=[]
    for n in range(0,len(delta)-window+1,window):
        if float(delta[n:n+window].mean())<.18:quiet.append(round(n/sample_fps,2))
    loops=[]
    # Exact/near-identical short repeating sequences only; legitimate scene returns
    # require human review and are not automatically called plagiarism or filler.
    for lag in range(max(2,int(sample_fps*.6)),min(int(sample_fps*3)+1,len(a)//3+1)):
        repeat=np.abs(a[lag:]-a[:-lag]).mean(axis=(1,2,3))
        if len(repeat)>=lag*2 and float(np.mean(repeat<.1))>.92 and float(delta.mean())>.18:
            loops.append(round(lag/sample_fps,2))
    errors=[]
    if quiet:errors.append('half_second_non_subtitle_motion_missing')
    if longest/sample_fps>=1:errors.append('long_freeze')
    if loops:errors.append('obvious_short_loop')
    if int(np.count_nonzero(flash>35))>=3:errors.append('repeated_high_contrast_flashes')
    return dict(status='technical_motion_alarm' if errors else 'awaiting_independent_style_review',errors=errors,
        non_subtitle_delta_mean=float(delta.mean()),quiet_window_starts=quiet,longest_freeze_seconds=longest/sample_fps,
        repeated_period_candidates=loops,high_contrast_jump_count=int(np.count_nonzero(flash>35)),
        subtitle_region_excluded=True,aesthetic_review_passed=False,semantic_motion_verified=False,
        flash_frequency_measured=False,
        high_contrast_alarm_interpretation='Legacy repeated_high_contrast_flashes code counts cumulative luminance changes, not alternating flash frequency; natural fades can trigger it.',
        limitations=['Particle-only motion can pass; human must reject static-PPT storytelling disguised by decoration',
                    'Near-exact short loops only; not comprehensive loop or photosensitivity certification'])


def audit_video(path):
    raw=subprocess.run(['ffmpeg','-v','error','-i',str(path),'-vf','fps=4,scale=160:90','-f','rawvideo','-pix_fmt','rgb24','pipe:1'],check=True,capture_output=True).stdout
    return metrics(np.frombuffer(raw,np.uint8).reshape(-1,90,160,3))


def render(source,source_sha256,out_parent,*,source_start=30):
    source=Path(source).resolve()
    if sha(source)!=source_sha256:raise ValueError('Source hash mismatch')
    info=json.loads(subprocess.run(['ffprobe','-v','error','-show_format','-of','json',str(source)],check=True,capture_output=True).stdout)
    if source_start<0 or source_start+9>float(info['format']['duration']):raise ValueError('Source segment out of range')
    out=Path(out_parent).resolve()/('remotion-'+uuid.uuid4().hex);public=out/'public';public.mkdir(parents=True)
    shutil.copy2(source,public/'source.mp4')
    props=out/'props.json';props.write_text(json.dumps(dict(sourceFile='source.mp4',sourceStart=source_start)))
    target=out/'motion-style-preview.mp4'
    args=['node',str(MOTION/'node_modules/@remotion/cli/remotion-cli.js'),'render','src/index.tsx','NewsMotionStylePreview',str(target),f'--public-dir={public}',f'--props={props}','--codec=h264','--pixel-format=yuv420p','--crf=20','--concurrency=2','--is-production=false']
    result=subprocess.run(args,cwd=MOTION,capture_output=True,text=True,timeout=600)
    (out/'render.log').write_text(result.stdout+'\n'+result.stderr)
    if result.returncode:raise RuntimeError('Remotion style render failed; inspect local render.log')
    subprocess.run(['ffmpeg','-v','error','-i',str(target),'-f','null','-'],check=True,capture_output=True)
    if sha(source)!=source_sha256 or sha(public/'source.mp4')!=source_sha256:raise ValueError('Source changed while rendering')
    report=audit_video(target)
    report.update(scope='private-style-audition',renderer='Remotion 4.0.543',output_sha256=sha(target),source_sha256=source_sha256,
        source_start=source_start,source_seconds=9,seconds=13,full_decode=True,no_audio=True,tts_called=False,
        formal_film_complete=False,default_style_changed=False,published=False,scheduled=False,
        source_author='OpenAI',source_url='https://openai.com/index/introducing-chatgpt-wallet/',
        rights_note='Private source-commentary/style evaluation; no public redistribution clearance claimed',
        remotion_license_basis='Private noncommercial style evaluation; verify applicable Remotion terms before other use. is-production=false is not a license exemption.')
    (out/'style-qa.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    return {'output':str(target),'report':str(out/'style-qa.json'),**report}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('sha256');p.add_argument('output_parent');p.add_argument('--source-start',type=float,default=30)
    a=p.parse_args();print(json.dumps(render(a.source,a.sha256,a.output_parent,source_start=a.source_start),ensure_ascii=False))
