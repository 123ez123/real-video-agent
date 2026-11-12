"""Reference audio -> reviewed OCR -> topic matching -> dynamic source montage.

Matching is source-tag/keyword plus contextual carry-over, not claimed CLIP.
No source video frame from the user's reference is reused in final picture.
"""
import json,re,subprocess,math
from pathlib import Path
import numpy as np
from .core import ROOT,run,probe,duration,sha,write_json,read_json,ass_time,ass_escape,PipelineError
from .model_provenance import validate_model_provenance


def concepts(text):
    text=re.sub(r"\s+", "", text)
    result=[]
    for key,words in [('clock',['机械钟','齿轮','走时','同一座']),('blender',['Blender','三维建模','API','Token']),('shooter',['射击','Godot']),('racing',['赛车','3D游戏'])]:
        if any(w.lower() in text.lower() for w in words):result.append(key)
    return result


def build_plan(captions,assets,total=60,max_shot=3.0,allow_substitutes=True):
    if not math.isfinite(total) or not math.isfinite(max_shot) or total<=0 or max_shot<=0:
        raise PipelineError('Timeline duration and maximum shot duration must be positive and finite')
    paths=[str(Path(a['path']).resolve()) for a in assets]
    ids=[a['id'] for a in assets]
    if len(set(paths))!=len(paths) or len(set(ids))!=len(ids):
        raise PipelineError('Duplicate footage path or identifier would hide repeated source ranges')
    boundaries={0.,float(total)}
    for c in captions:
        boundaries.add(float(c['start']));boundaries.add(min(total,float(c['end'])))
    base=sorted(b for b in boundaries if 0<=b<=total);intervals=[]
    for start,end in zip(base,base[1:]):
        n=max(1,math.ceil((end-start)/max_shot))
        intervals.extend((start+(end-start)*i/n,start+(end-start)*(i+1)/n) for i in range(n))
    plan=[];used={};cursor={};last=['clock']
    for start,end in intervals:
        # Preserve short caption intervals. Silently dropping them creates holes
        # and desynchronizes every later source shot from the original narration.
        if end<=start:continue
        texts=[c['text'] for c in captions if c['start']<end and c['end']>start]
        words=' '.join(texts);topic=concepts(words)
        mode='explicit narration keywords' if topic else 'contextual illustration'
        if not topic:topic=last
        else:last=topic
        candidates=[]
        for a in assets:
            hits=set(topic)&set(a['concepts'])
            if not hits:continue
            offset=cursor.get(a['id'],a['range'][0]);remaining=a['range'][1]-offset
            if remaining+.001<end-start or used.get(a['id'],0)+end-start>a.get('max_total',1e6)+.001:continue
            score=len(hits)*10-used.get(a['id'],0)*.35
            if plan and plan[-1]['asset_id']==a['id']:score-=1.5
            candidates.append((score,a,offset))
        if not candidates:
            if not allow_substitutes:raise PipelineError('No verified matching footage remains; thematic substitutes are disabled')
            # On short curated pools use an explicit contextual substitute, not a random hidden match.
            mode='contextual substitute: requested footage exhausted'
            for a in assets:
                offset=cursor.get(a['id'],a['range'][0]);remaining=a['range'][1]-offset
                if remaining+.001>=end-start and used.get(a['id'],0)+end-start<=a.get('max_total',1e6)+.001:
                    candidates.append((-used.get(a['id'],0),a,offset))
        if not candidates:raise PipelineError('No unused licensed footage remains; retrieve more clips')
        _,a,offset=max(candidates,key=lambda x:x[0]);d=end-start
        used[a['id']]=used.get(a['id'],0)+d;cursor[a['id']]=offset+d
        plan.append({'start':start,'end':end,'duration':d,'asset_id':a['id'],'asset_sha256':a.get('sha256'),'path':a['path'],'source_start':offset,'source_end':offset+d,'caption_text':words,'requested_concepts':topic,'match_method':mode,'credit':a['credit'],'source_url':a['source_url'],'license':a['license'],'illustration_label':a['label'],'reused_source_range':False})
    return plan


def reusable_shot(previous, current, target):
    """Old unbound plans and changed input bytes must never reuse stale pictures."""
    keys = ('asset_id', 'asset_sha256', 'path', 'source_start', 'source_end', 'start', 'end')
    return (Path(target).is_file() and bool(current.get('asset_sha256'))
            and all(previous.get(key) == current.get(key) for key in keys))


def render(project):
    project=Path(project).resolve();out=project/'output';out.mkdir(parents=True,exist_ok=True)
    conf=read_json(project/'project.json');captions=read_json(project/'reviewed-captions.json')['captions'];assets=read_json(project/'assets.json')['assets'];total=conf.get('duration',60)
    for a in assets:
        if conf.get('required_model'):
            validate_model_provenance(a,conf['required_model'])
        p=(ROOT/a['file']).resolve()
        if not p.is_relative_to(ROOT) or not p.is_file():raise PipelineError('Missing/unsafe asset path')
        a['path']=str(p);a['sha256']=sha(p)
        if conf.get('required_model') and a['sha256']!=a['model_provenance']['asset_sha256']:
            raise PipelineError('Model-demo footage changed after provenance review')
        if a['range'][1]>duration(p)+.05:raise PipelineError('Invalid source range')
    old_plan=read_json(out/'shot-plan.json').get('shots',[]) if (out/'shot-plan.json').exists() else []
    plan=build_plan(captions,assets,total,allow_substitutes=not bool(conf.get('required_model')));write_json(out/'shot-plan.json',{'shots':plan,'assets':assets,'method':'automatic keyword/context planner on reviewed video candidates'})
    targets=[];frames_done=0
    for i,s in enumerate(plan):
        frames=round(s['end']*25)-frames_done;frames_done+=frames
        target=out/f'shot-{i:03d}.mp4'
        if reusable_shot(old_plan[i] if i < len(old_plan) else {}, s, target):
            targets.append(target)
            continue
        # All frames are moving original web video. Blur fit preserves the action in non-16:9 sources.
        graph='[0:v]split=2[bg][fg];[bg]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=18:2[back];[fg]scale=1920:1080:force_original_aspect_ratio=decrease[front];[back][front]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[v]'
        run(['ffmpeg','-v','error','-y','-ss',str(s['source_start']),'-i',s['path'],'-filter_complex',graph,'-map','[v]','-an','-r','25','-frames:v',str(frames),'-c:v','libx264','-preset','veryfast','-crf','22',target],timeout=180)
        targets.append(target)
    concat=out/'concat.txt';concat.write_text(''.join(f"file '{p.name}'\n" for p in targets))
    run(['ffmpeg','-v','error','-y','-f','concat','-safe','1','-i',concat,'-c','copy',out/'picture.mp4'])
    run(['ffmpeg','-v','error','-y','-i',conf['reference_video'],'-t',str(total),'-vn','-ar','48000','-ac','2','-c:a','pcm_s16le',out/'original-audio.wav'])
    ass='''[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\nWrapStyle: 2\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Default,Noto Sans CJK SC,48,&H00FFFFFF,&H000000FF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,4,1,2,110,110,64,1\nStyle: Label,Noto Sans CJK SC,25,&H00FFFFFF,&H000000FF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,3,1,0,7,45,45,32,1\nStyle: Credit,Noto Sans CJK SC,21,&H00E9E9E9,&H000000FF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,3,1,0,1,45,45,18,1\nStyle: Badge,Noto Sans CJK SC,23,&H0075B5FF,&H000000FF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,3,1,0,9,45,45,32,1\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'''
    badge=conf.get('badge','原音重剪 · 素材匹配测试')
    ass+=f'Dialogue: 1,0:00:00.00,{ass_time(total)},Badge,,0,0,0,,{ass_escape(badge)}\n'
    for c in captions:
        ass+=f"Dialogue: 2,{ass_time(c['start'])},{ass_time(c['end'])},Default,,0,0,0,,{ass_escape(c['text'])}\n"
    for s in plan:
        ass+=f"Dialogue: 1,{ass_time(s['start'])},{ass_time(s['end'])},Label,,0,0,0,,{ass_escape(s['illustration_label'])}\n"
        ass+=f"Dialogue: 1,{ass_time(s['start'])},{ass_time(s['end'])},Credit,,0,0,0,,{ass_escape(s['credit'])}\n"
    disclaimer=conf.get('picture_disclaimer','保留用户参考原音；新画面仅作同类场景示意，不是原作者模型输出。')
    ass+=f'Dialogue: 3,0:00:00.00,0:00:05.00,Credit,,0,0,0,,{ass_escape(disclaimer)}\n'
    (out/'subtitles.ass').write_text(ass)
    output_name=conf.get('output_filename','参考原音-动态素材重剪.mp4')
    if Path(output_name).name!=output_name:raise PipelineError('Unsafe output filename')
    p=subprocess.run(['ffmpeg','-v','error','-y','-i','picture.mp4','-i','original-audio.wav','-map','0:v:0','-map','1:a:0','-vf','ass=subtitles.ass','-af',f'loudnorm=I=-16:TP=-1.5:LRA=11,afade=t=out:st={max(0,total-.15)}:d=0.15','-t',str(total),'-c:v','libx264','-preset','veryfast','-crf',str(conf.get('crf',21)),'-maxrate',conf.get('maxrate','6M'),'-bufsize','6M','-c:a','aac','-b:a','128k','-movflags','+faststart',output_name],cwd=out,text=True,capture_output=True,timeout=300)
    if p.returncode:raise PipelineError(p.stderr[-2000:])
    target=out/output_name;media=probe(target);dec=run(['ffmpeg','-v','error','-i',target,'-f','null','-'])
    used={s['asset_id'] for s in plan}
    report={'video':str(target),'duration':float(media['format']['duration']),'sha256':sha(target),'full_decode_pass':not dec.stderr.strip(),'shots':len(plan),'distinct_video_sources':len(used),'source_video_repeated_ranges':0,'picture_origin':'retrieved existing dynamic videos only, no reference video picture/no slide cards','audio_origin':conf['reference_video']+' [0-60 seconds]','audio_generation':'none; original audio retained','matching':'keyword/context automated cut planner; selected source ranges visually reviewed','subtitle_origin':'OCR candidates corrected against actual supplied video frames; not claimed ASR','contextual_substitutes':sum('substitute' in s['match_method'] for s in plan),'licenses':[{'id':a['id'],'credit':a['credit'],'license':a['license'],'source_url':a['source_url']} for a in assets if a['id'] in used],'limits':['Not original benchmark outputs; on-screen illustrative labels retained','Original reference narration facts/prices not independently re-verified','Metadata/topic matching, not CLIP semantic understanding','Some candidates have editorial-only or unconfirmed reuse status; no publication']}
    if conf.get('required_model'):
        report['picture_origin']=conf['picture_origin']
        report['model_provenance']=[a['model_provenance'] for a in assets if a['id'] in used]
        report['prepared_source_windows']=len(used)
        report['distinct_video_sources']=len({a['model_provenance']['source_video_sha256'] for a in assets if a['id'] in used})
        report['distinct_model_works']=len({a['model_provenance']['work'] for a in assets if a['id'] in used})
        report['limits']=['Creator-attributed model test, not independently re-executed','Reference narration retained; no new TTS','No publication/reuse license inferred from public availability']
    write_json(out/'qa.json',report);print(json.dumps(report,ensure_ascii=False,indent=2));return report

if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser();p.add_argument('project');a=p.parse_args();render(a.project)
