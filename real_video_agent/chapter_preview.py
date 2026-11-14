"""Low-cost chapter-boundary proof using an existing film, never fresh TTS.

This previews presentation only. It does not certify rewritten narration or
replace the normal episode compile -> voice -> match -> render -> review flow.
"""
import argparse
import json
import subprocess
from pathlib import Path
import numpy as np

from .chapter_motion import render_title
from .download_support import digest,write_json
from .minute_pipeline import run,probe


def audit_preview_audio(source,after,*,start,length,cut,hold=2.8):
    def pcm(path,at,seconds):
        r=subprocess.run(['ffmpeg','-v','error','-ss',str(at),'-t',str(seconds),'-i',str(path),'-vn','-ar','48000','-ac','2','-f','f32le','pipe:1'],capture_output=True,check=True)
        return np.frombuffer(r.stdout,dtype='<f4')
    def compare(a,b):
        n=min(len(a),len(b));a=a[:n].astype(float);b=b[:n].astype(float)
        if n==0:raise ValueError('Empty preview audio comparison')
        error=float(np.sqrt(np.mean((a-b)**2))/max(1e-8,np.sqrt(np.mean(a*a))))
        correlation=float(np.corrcoef(a,b)[0,1]) if np.max(np.abs(a))>1e-5 else 1.0
        return dict(correlation=correlation,normalized_rmse=error,passed=correlation>.98 and error<.2)
    left=compare(pcm(source,start+.1,cut-.2),pcm(after,.1,cut-.2))
    right=compare(pcm(source,start+cut+.1,length-cut-.2),pcm(after,cut+hold+.1,length-cut-.2))
    silence=pcm(after,cut+.1,hold-.2)
    peak=float(np.max(np.abs(silence)))
    report=dict(before=left,after=right,title_interior_peak=peak,passed=left['passed'] and right['passed'] and peak<.0001,
                method='Decoded AAC before/after the insertion, excluding 100ms codec boundaries; technical signal comparison, not listening')
    if not report['passed']:raise ValueError('Preview audio preservation failed: '+json.dumps(report))
    return report


def preview(project,output,*,before_clause,from_clause,through_clause,title,kicker='',number=None):
    root=Path(project).resolve();out=Path(output).resolve()
    if out==root or out.is_relative_to(root):raise ValueError('Preview must be separate from the source episode')
    out.mkdir(parents=True,exist_ok=True)
    read=lambda p:json.loads(p.read_text(encoding='utf-8'))
    source=root/'rendered/one-minute-final.mp4';qa=read(root/'rendered/qa.json')
    if not qa.get('passed') or digest(source)!=qa['sha256']:raise ValueError('Preview source is stale or unverified')
    shots=read(root/'rendered/timeline.json')['shots'];timing=read(root/'voice/timing.json')
    if not 0<=from_clause<before_clause<=through_clause<len(timing['clauses']):raise ValueError('Invalid preview clause range')
    spans=lambda i:[s for s in shots if s['clause']==i]
    start=min(s['start'] for s in spans(from_clause));end=max(s['end'] for s in spans(through_clause))
    cut=min(s['start'] for s in spans(before_clause))
    if not timing['clauses'][before_clause-1]['end']<=cut<=timing['clauses'][before_clause]['start']:
        raise ValueError('Preview boundary would cut narration')
    if any(w['start']<cut<w['end'] for w in timing.get('pause_windows',[])):raise ValueError('Boundary cuts original audio')
    brief=read(root/'brief.json');cid=brief['beats'][before_clause].get('chapter_id')
    ordinal=next((i+1 for i,c in enumerate(brief.get('chapters',[])) if c['id']==cid),None)
    if ordinal is None:raise ValueError('Preview needs a known chapter')
    if number is not None and number!=ordinal:raise ValueError('Preview number must match existing burned-in chapter label')
    spec=dict(title=title,kicker=kicker,number=ordinal,duration_seconds=2.8)
    animation=out/'chapter-title.mp4';brand=read(root/'episode.json').get('brand','真实素材 · 看懂 AI')
    render_title(spec,animation,brand=brand)
    length=end-start;local=cut-start
    base=out/'before.mp4';after=out/'after.mp4'
    encode=['-c:v','libx264','-preset','veryfast','-crf','21','-pix_fmt','yuv420p','-threads','4','-c:a','aac','-b:a','192k','-movflags','+faststart']
    run(['ffmpeg','-v','error','-y','-ss',start,'-t',length,'-i',source,'-vf','scale=1280:720,fps=30',*encode,base])
    graph=(f'[0:v]split=2[pre][post];[pre]trim=end={local},setpts=PTS-STARTPTS,scale=1280:720,setsar=1,fps=30[v0];'
           f'[post]trim=start={local},setpts=PTS-STARTPTS,scale=1280:720,setsar=1,fps=30[v2];'
           '[1:v]setpts=PTS-STARTPTS,scale=1280:720,setsar=1,fps=30[v1];'
           f'[0:a]asplit=2[apre][apost];[apre]atrim=end={local},asetpts=PTS-STARTPTS[a0];'
           f'[apost]atrim=start={local},asetpts=PTS-STARTPTS[a2];'
           'anullsrc=r=48000:cl=stereo,atrim=duration=2.8[a1];'
           '[v0][a0][v1][a1][v2][a2]concat=n=3:v=1:a=1[v][a]')
    run(['ffmpeg','-v','error','-y','-ss',start,'-t',length,'-i',source,'-i',animation,'-filter_complex',graph,'-map','[v]','-map','[a]',*encode,after])
    run(['ffmpeg','-v','error','-xerror','-i',after,'-f','null','-'])
    actual=float(probe(after)['format']['duration'])
    if abs(actual-length-2.8)>.08:raise ValueError('Preview duration is not source duration plus chapter title')
    original_windows=[dict(source_start=w['start'],source_end=w['end'],preview_start=w['start']-start+(2.8 if w['start']>=cut else 0),preview_end=w['end']-start+(2.8 if w['start']>=cut else 0)) for w in timing.get('pause_windows',[]) if start<=w['start']<w['end']<=end]
    report=dict(source_sha256=qa['sha256'],source_range=[start,end],boundary=cut,title_window=[local,local+2.8],
                before_sha256=digest(base),after_sha256=digest(after),duration=actual,original_windows=original_windows,
                fresh_tts_requests=0,new_source_downloads=0,tempo_ratio=1,full_decode=True,subjective_listening_verified=False,
                scope='Chapter animation and boundary preview from existing final; does not validate rewritten writing or a new full film.')
    report['audio_preservation']=audit_preview_audio(source,after,start=start,length=length,cut=local)
    write_json(out/'preview-report.json',report)
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('project');p.add_argument('output')
    p.add_argument('--before-clause',type=int,required=True);p.add_argument('--from-clause',type=int,required=True);p.add_argument('--through-clause',type=int,required=True)
    p.add_argument('--title',required=True);p.add_argument('--kicker',default='');p.add_argument('--number',type=int)
    a=p.parse_args();print(json.dumps(preview(a.project,a.output,before_clause=a.before_clause,from_clause=a.from_clause,through_clause=a.through_clause,title=a.title,kicker=a.kicker,number=a.number),ensure_ascii=False))


if __name__=='__main__':main()
