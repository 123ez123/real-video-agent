"""Render an agent-authored, source-bound one-minute editorial preview.

The agent supplies research/script/shot choices. This module handles acquisition,
voice, source-range checks, packaging, subtitles, mixing, rendering and QA.
It never fabricates human-review flags or publishes the result.
"""
import argparse
import asyncio
import json
import math
from pathlib import Path
import re
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .download_support import digest, write_json
from .minute_voice import prepare, write_wav

BG='#101719';WHITE='#f5f2e9';MUTED='#aab8b7';ACCENT='#f2b357';TEAL='#7ed8c4'


def run(args, *, cwd=None, log=None, timeout=600):
    result=subprocess.run([str(a) for a in args],cwd=cwd,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout)
    if log:Path(log).write_text(result.stdout+result.stderr,encoding='utf-8')
    if result.returncode:raise RuntimeError(result.stderr[-4000:])
    return result


def probe(path):
    return json.loads(run(['ffprobe','-v','error','-show_format','-show_streams','-of','json',path]).stdout)


def font(size,bold=False):
    candidates=['C:/Windows/Fonts/msyhbd.ttc' if bold else 'C:/Windows/Fonts/msyh.ttc',
                '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc' if bold else '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc']
    for p in candidates:
        if Path(p).exists():return ImageFont.truetype(p,size)
    raise RuntimeError('Chinese font not available')


def text(d,xy,value,size=36,color=WHITE,bold=False):
    d.text(xy,value,font=font(size,bold),fill=color)


def screenshot_text_layout(value):
    """Wrap by rendered width, not narration punctuation; reserve the credit area."""
    lines=[];current='';f=font(35,True)
    for ch in value:
        if current and f.getlength(current+ch)>980:
            lines.append(current);current=''
        current+=ch
    if current:lines.append(current)
    if len(lines)>3:raise ValueError('Screenshot summary too long; shorten without losing attribution')
    return lines,min(460,490-45*len(lines))


def graphic(shot,index,total,path):
    card=shot['kind']=='card'
    im=Image.new('RGBA',(1920,1080),BG if card or shot['kind']=='document' else (0,0,0,0));d=ImageDraw.Draw(im)
    if not card:
        # Gentle top and bottom masks leave the action area unobscured.
        for y in range(180):
            d.line((0,y,1919,y),fill=(5,12,15,int(180*(1-y/180))))
        for y in range(830,1080):
            d.line((0,y,1919,y),fill=(5,12,15,int(190*(y-830)/250)))
    d.rectangle((62,47,68,79),fill=ACCENT)
    text(d,(86,45),shot.get('brand','一分钟 · 看懂 AI'),27,WHITE,True)
    text(d,(1380,47),shot.get('label','SKILD S1  /  公开演示解读'),23,MUTED)
    text(d,(70,114),shot['phase'],24,TEAL,True)
    if not card:
        text(d,(70,151),shot.get('headline',''),54,WHITE,True)
        text(d,(72,899),shot['credit'],23,WHITE)
        if shot.get('footage_label'):
            label=shot['footage_label']
            d.rounded_rectangle((1370,103,1895,143),radius=8,fill=(8,14,22,230))
            text(d,(1384,109),label,23,WHITE,True)
        if shot.get('energetic'):
            width=min(1550,80+len(shot.get('headline',''))*58)
            d.rounded_rectangle((58,145,width,234),radius=12,fill=(7,13,20,220))
            text(d,(78,153),shot.get('headline',''),59,ACCENT,True)
        if shot.get('quote'):
            q=shot['quote'];d.rounded_rectangle((1100,330,1850,740),radius=20,fill=(12,20,27,239))
            text(d,(1140,362),q.get('label','社区反馈 · 中文摘要'),27,TEAL,True)
            for j,line in enumerate(q['lines']):text(d,(1140,427+j*62),line,38,WHITE,True)
            text(d,(1140,665),q['author'],25,MUTED)
        if shot.get('community_capture'):
            c=shot['community_capture'];screen=Image.open(c['path']).convert('RGBA')
            if c.get('crop'):screen=screen.crop(c['crop'])
            summary_lines,max_height=screenshot_text_layout(c['summary'])
            panel_width=1600 if shot['kind']=='document' else 1020
            screen.thumbnail((panel_width,max_height),Image.Resampling.LANCZOS)
            factor=min(panel_width/screen.width,max_height/screen.height)
            screen=screen.resize((round(screen.width*factor),round(screen.height*factor)),Image.Resampling.LANCZOS)
            x=60;y=330
            d.rounded_rectangle((x-18,y-65,x+panel_width+18,844),radius=18,fill=(8,14,22,244))
            text(d,(x,y-49),'社区原帖截图  /  '+c['author']+'  /  '+c['date'],27,TEAL,True)
            im.alpha_composite(screen,(x,y))
            for line_no,line in enumerate(summary_lines):
                text(d,(x+15,y+screen.height+18+line_no*45),line,35,ACCENT,True)
            text(d,(72,865),'社区个案，非统计结论  ·  截图保留原文，中文为本片摘要',23,WHITE)
        elif shot.get('comparison_panels'):
            for x,panel in zip((100,1010),shot['comparison_panels']):
                text(d,(x,253),panel['label'],30,TEAL,True)
            text(d,(72,865),'原片局部放大对比 · 来源与上下屏身份已核对',23,WHITE)
        elif shot.get('metrics'):
            for x,metric in zip((90,1510),shot['metrics']):
                d.rounded_rectangle((x-18,400,x+310,640),radius=20,fill=(8,14,22,235))
                text(d,(x,420),metric['label'],29,TEAL,True)
                text(d,(x,476),metric['value'],55,ACCENT,True)
                text(d,(x,557),metric['detail'],32,WHITE)
    else:
        kind=shot['card']
        if kind=='editorial':
            text(d,(100,220),shot['headline'],72,WHITE,True)
            for j,line in enumerate(shot.get('lines',[])):text(d,(110,390+j*104),line,64,ACCENT if j==0 else WHITE,True)
        elif kind=='mechanism':
            text(d,(100,205),'示范一次，改变的是任务提示',62,WHITE,True)
            labels=[('已有能力','大规模预训练'),('这次要做什么','一段示范视频'),('实际执行','机械臂动作')]
            for j,(small,big) in enumerate(labels):
                x=100+j*590;d.rounded_rectangle((x,370,x+530,670),radius=22,fill='#1c292c',outline='#3f5555',width=2)
                text(d,(x+38,420),small,30,MUTED);text(d,(x+38,495),big,47,ACCENT if j==1 else WHITE,True)
                if j<2:text(d,(x+542,486),'→',42,TEAL)
            text(d,(103,745),'新任务不单独微调  ≠  模型从未训练',39,TEAL,True)
        elif kind=='pretraining':
            text(d,(100,205),'「看一遍」之前，已经训练过',65,WHITE,True)
            text(d,(110,368),'预训练',93,WHITE,True)
            text(d,(112,503),'获得广泛的操作能力',36,MUTED)
            text(d,(840,382),'＋',86,TEAL,True)
            text(d,(1080,368),'视频提示',93,ACCENT,True)
            text(d,(1082,503),'指定这一次的任务',36,MUTED)
            d.rectangle((110,635,1770,638),fill='#3f5555')
            text(d,(110,698),'一次示范，是调用已有能力的线索',49,TEAL,True)
        elif kind in ('number','metric'):
            text(d,(100,199),'这个「66%」，到底代表什么？',62,WHITE,True)
            text(d,(110,312),'66%',200,ACCENT,True)
            text(d,(120,580),'Skild 内部评测 · 未见任务',30,MUTED)
            if kind=='number':
                text(d,(800,382),'视频提示',52,WHITE,True)
                d.rounded_rectangle((800,470,1690,518),radius=12,fill=ACCENT)
                text(d,(800,550),'语言提示基线  9%',39,MUTED)
                d.rounded_rectangle((800,625,921,663),radius=10,fill='#526766')
                text(d,(110,779),'相同预训练规模下的厂商内部比较',32,MUTED)
            else:
                text(d,(780,378),'累计分步成功率指标',54,WHITE,True)
                text(d,(780,497),'≠',100,ACCENT,True)
                text(d,(945,525),'整段任务完成率',46,WHITE,True)
                text(d,(110,779),'指标定义不同，不能混读成「三分之二能独立做完」',32,MUTED)
        elif kind=='intervention':
            text(d,(100,202),'失败后，还有人工恢复',67,WHITE,True)
            d.rectangle((110,350,123,745),fill=ACCENT)
            text(d,(165,365),'评测协议要点',29,TEAL,True)
            text(d,(165,445),'任务中途失败',57,WHITE,True)
            text(d,(165,535),'人工恢复后，继续评估后续步骤',48,WHITE,True)
            text(d,(165,666),'原文说明：人工干预主要用于语言提示基线',31,MUTED)
            text(d,(110,803),'来源中文摘要 · 非独立复测',26,MUTED)
        elif kind=='verdict':
            text(d,(100,205),'从「会做」到「可靠」，还差哪些证据？',59,WHITE,True)
            for j,(n,title,detail) in enumerate([('01','完整做完','整段任务成功率'),('02','换了环境','不同桌面、物体与布局'),('03','少人接手','失败与人工介入次数')]):
                x=100+j*590;d.rounded_rectangle((x,360,x+530,735),radius=20,fill='#1c292c')
                text(d,(x+35,392),n,32,ACCENT,True);text(d,(x+35,478),title,55,WHITE,True);text(d,(x+35,587),detail,29,MUTED)
        else:raise ValueError('Unknown editorial card')
        text(d,(100,876),shot.get('credit','依据：Skild AI 技术说明（2026.08）  ·  本片分析'),23,MUTED)
    # Two-segment chapter progress line, independent of source footage.
    d.rectangle((70,1054,1850,1057),fill='#2d4142')
    d.rectangle((70,1054,70+int(1780*(index+1)/total),1057),fill=ACCENT)
    im.save(path)


def stamp(s):
    ticks=round(s*100);return f'{ticks//360000}:{ticks//6000%60:02}:{ticks//100%60:02}.{ticks%100:02}'


def caption_chunks(text_value,limit=19):
    pieces=[p for p in re.split(r'(?<=[，。！？：；])',text_value) if p]
    result=[]
    for p in pieces:
        while len(p)>limit:
            result.append(p[:limit]);p=p[limit:]
        if p:result.append(p)
    return result


def still_motion_filter(frames, *, alpha=False, offset_frames=0):
    """Slow 3% push-in; content stays inside the renderer's safe margins."""
    if frames<=0:raise ValueError('Motion needs positive frame count')
    if alpha:
        duration=frames/30
        offset=offset_frames/30
        return f"scale=w='iw*(1+0.03*(t+{offset:.8f})/{duration:.8f})':h='ih*(1+0.03*(t+{offset:.8f})/{duration:.8f})':eval=frame,crop=1920:1080:(iw-1920)/2:(ih-1080)/2,format=rgba"
    return f"zoompan=z='1+0.03*on/{frames}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s=1920x1080:fps=30,format=yuv420p"


def subtitles(timing,out,limit=19):
    header='''[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Microsoft YaHei,47,&H00F4F4F4,&H00FFFFFF,&H00101818,&H90000000,-1,0,0,0,100,100,1,0,1,2,1,2,90,90,74,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''
    events=[];rows=[]
    for c in timing['clauses']:
        parts=caption_chunks(c['text'],limit);count=sum(map(len,parts));start=c['start'];cursor=0
        for part in parts:
            end=start+(c['end']-c['start'])*len(part)/count
            matched=[w for w in c.get('words',[]) if w['char_start']<cursor+len(part) and w['char_end']>cursor]
            if matched:start=matched[0]['start'];end=matched[-1]['end']
            if rows and start<rows[-1]['end']:
                # A caption length boundary can divide a TTS word. Share its
                # interval, never show overlapping captions on separate lines.
                boundary=(rows[-1]['end']+start)/2
                rows[-1]['end']=boundary;start=boundary
            safe=part.replace('\\','').replace('{','').replace('}','')
            rows.append({'start':start,'end':end,'text':safe});start=end;cursor+=len(part)
    events=[f'Dialogue: 0,{stamp(c["start"])},{stamp(c["end"])},Default,,0,0,0,,{{\\fad(65,40)}}{c["text"]}' for c in rows]
    (out/'subtitles.ass').write_text(header+'\n'.join(events)+'\n',encoding='utf-8')
    def srt(t):
        ms=round(t*1000);return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
    (out/'subtitles.srt').write_text('\n\n'.join(f'{i+1}\n{srt(c["start"])} --> {srt(c["end"])}\n{c["text"]}' for i,c in enumerate(rows))+'\n',encoding='utf-8')
    return rows


def make_music(path,shot_starts):
    """Original quiet electronic bed, generated locally; no borrowed song."""
    sr=48000;t=np.arange(sr*60)/sr;audio=np.zeros(len(t),dtype=np.float32)
    # Very soft sustained tones, sparse plucks, and chapter cues.
    for i,f in enumerate([130.8128,155.5635,195.9977]):
        audio+=(.0035*np.sin(2*np.pi*f*t)+.001*np.sin(2*np.pi*f*2*t))*(.65+.35*np.sin(2*np.pi*.06*t+i))
    for n,start in enumerate(np.arange(.3,59,1.2)):
        a=int(start*sr);length=min(int(sr*.55),len(t)-a);z=np.arange(length)/sr
        f=[261.6256,311.127,391.9954,466.1638][n%4]
        audio[a:a+length]+=.006*np.sin(2*np.pi*f*z)*np.exp(-8*z)
    for start in shot_starts:
        a=int(start*sr);length=min(int(sr*.08),len(t)-a);z=np.arange(length)/sr
        audio[a:a+length]+=.009*np.sin(2*np.pi*(950*z-900*z*z))*np.exp(-65*z)
    audio*=np.minimum(1,t/1.2)*np.minimum(1,(60-t)/1.5)
    write_wav(path,audio)


def validate_ranges(shots,assets):
    intervals={}
    for shot in shots:
        if not math.isfinite(shot['duration']) or shot['duration']<=0:raise ValueError('Shot duration must be positive and finite')
        if shot['kind']=='document':
            c=shot.get('community_capture',{})
            if not c.get('sha256') or digest(c['path'])!=c['sha256']:raise ValueError('Document source changed after review')
            if shot['duration']>8:raise ValueError('Document shot exceeds reading budget')
        if shot['kind']!='video':continue
        asset=assets[shot['asset']];start=shot['source_start'];end=start+shot['duration']
        if not math.isfinite(start) or start<0 or end>asset['duration_seconds']+.02:raise ValueError('Source range exceeds verified media')
        if not shot.get('review_note'):raise ValueError('Explicit visual review note required')
        for a,b in intervals.get(asset['sha256'],[]):
            if max(start,a)<min(end,b)-.001:raise ValueError('Repeated source interval rejected; acquire or rewrite instead')
        intervals.setdefault(asset['sha256'],[]).append((start,end))
    if sum(s['duration'] for s in shots if s['kind']=='document')>14:raise ValueError('Too much document-only screen time')
    return intervals


def source_video_filter(shot):
    """Keep model labels in view; optionally rearrange a reviewed stacked comparison."""
    prefix='[0:v]'
    layout=shot.get('comparison_layout')
    if shot.get('comparison_panels') and not shot.get('community_capture'):
        panels=shot['comparison_panels']
        if len(panels)!=2:raise ValueError('Comparison requires exactly two reviewed panels')
        chunks=['[0:v]split=2[p0][p1];']
        for i,p in enumerate(panels):
            x,y,w,h=p['crop']
            if not all(math.isfinite(v) for v in (x,y,w,h)) or not (0<=x<1 and 0<=y<1 and w>0 and h>0 and x+w<=1 and y+h<=1):raise ValueError('Comparison crop outside source')
            if not p.get('label') or len(p['label'])>40:raise ValueError('Comparison needs readable source panel identity')
            chunks.append(f'[p{i}]crop=trunc(iw*{w}/2)*2:trunc(ih*{h}/2)*2:trunc(iw*{x}/2)*2:trunc(ih*{y}/2)*2,scale=880:550:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=880:550:(ow-iw)/2:(oh-ih)/2:color=0x101719[c{i}];')
        return ''.join(chunks)+'[c0][c1]hstack=inputs=2,pad=1920:1080:80:310:color=0x101719,setsar=1,fps=30[v];'
    if shot.get('background_style')=='blurred_source' and not shot.get('community_capture'):
        return '[0:v]split=2[bg][fg];[bg]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=30:2,eq=brightness=-0.22:saturation=0.5[b];[fg]scale=1920:1080:force_original_aspect_ratio=decrease:force_divisible_by=2[f];[b][f]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30[v];'
    if layout=='stacked_to_side_by_side' and not shot.get('community_capture'):
        prefix='[0:v]split=2[upper][lower];[upper]crop=iw:ih/2:0:0[u];[lower]crop=iw:ih/2:0:ih/2[l];[u][l]hstack=inputs=2[paired];[paired]'
    if shot.get('community_capture'):
        scale='scale=750:540:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1920:1080:1100:300:color=0x101719'
    elif layout:
        scale='scale=1760:610:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1920:1080:(ow-iw)/2:260:color=0x101719'
    else:
        scale='scale=1920:1080:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1920:1080:(ow-iw)/2:(oh-ih)/2'
    return prefix+scale+',setsar=1,fps=30[v];'


def render(project, *, synthesize=False, acquire=False, free_online=False):
    project=Path(project).resolve();project.mkdir(exist_ok=True)
    if acquire:
        cmd=[sys.executable,'-m','real_video_agent','download-batch',str(project/'research/manifest.json'),'--out',str(project/'acquisition')]
        if (project/'acquisition').exists():cmd.append('--resume')
        run(cmd,log=project/'research/acquisition-replay.log',timeout=2400)
    if synthesize:asyncio.run(prepare(project,allow_free_online=free_online))
    plan=json.loads((project/'edit-plan.json').read_text(encoding='utf-8'))
    timing=json.loads((project/'voice/timing.json').read_text(encoding='utf-8'))
    assets={}
    for key,relative in plan['assets'].items():
        record=(project/relative).resolve()
        if not record.is_relative_to(project):raise ValueError('Asset record outside project')
        d=json.loads(record.read_text(encoding='utf-8'))
        if d['status']!='downloaded_and_decode_verified' or digest(d['file'])!=d['sha256']:raise ValueError('Unverified or changed media')
        assets[key]=d
    shots=[];clauses=timing['clauses'];bounds=[0]+[c['start']-.045 for c in clauses[1:]]+[60]
    for section in plan['sections']:
        index=section['clause'];start=bounds[index];end=bounds[index+1]
        parts=section['shots'];weights=sum(s.get('weight',1) for s in parts)
        first_frame=round(start*30);last_frame=round(end*30);acc=0
        for n,shot in enumerate(parts):
            acc+=shot.get('weight',1)
            stop=last_frame if n==len(parts)-1 else round(first_frame+(last_frame-first_frame)*acc/weights)
            begin=round(start*30) if n==0 else shots[-1]['end_frame']
            shots.append({**plan.get('style',{}),**shot,'clause':index,'start_frame':begin,'end_frame':stop,'start':begin/30,'end':stop/30,'duration':(stop-begin)/30,
                          'motion_group_frames':last_frame-first_frame,'motion_offset_frames':begin-first_frame})
    if shots[0]['start_frame']!=0 or shots[-1]['end_frame']!=1800 or any(s['end_frame']!=shots[i+1]['start_frame'] for i,s in enumerate(shots[:-1])):
        raise ValueError('Timeline must exactly cover 1800 continuous frames')
    intervals=validate_ranges(shots,assets)
    out=project/'rendered';out.mkdir(exist_ok=True)
    write_json(out/'timeline.json',{'shots':shots,'assets':{k:{x:d.get(x) for x in ('page_url','file','sha256','duration_seconds')} for k,d in assets.items()},'source_repeated_seconds':0,'review':'agent visual sampling, not human approval'})
    for i,shot in enumerate(shots):
        overlay=out/f'graphic-{i:03}.png';graphic(shot,i,len(shots),overlay)
        target=out/f'shot-{i:03}.mp4';frames=shot['end_frame']-shot['start_frame']
        if shot['kind'] in ('card','document'):
            args=['ffmpeg','-v','error','-y','-loop','1','-framerate','30','-i',overlay,'-vf',still_motion_filter(frames),'-frames:v',frames]
        else:
            overlay_chain='[1:v]'+still_motion_filter(shot['motion_group_frames'],alpha=True,offset_frames=shot['motion_offset_frames'])+'[g];' if shot.get('community_capture') or shot.get('quote') else '[1:v]format=rgba[g];'
            args=['ffmpeg','-v','error','-y','-ss',shot['source_start'],'-i',assets[shot['asset']]['file'],'-loop','1','-framerate','30','-i',overlay,
                  '-filter_complex',source_video_filter(shot)+overlay_chain+'[v][g]overlay=0:0:shortest=1,format=yuv420p[out]',
                  '-map','[out]','-frames:v',frames]
        args+=['-an','-c:v','libx264','-preset','veryfast','-crf','19','-threads','4',target]
        run(args,log=out/f'shot-{i:03}.log')
        print(f'render {i+1}/{len(shots)} ({shot["duration"]:.2f}s)',flush=True)
    (out/'concat.txt').write_text(''.join(f"file 'shot-{i:03}.mp4'\n" for i in range(len(shots))),encoding='utf-8')
    run(['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i','concat.txt','-c','copy','picture.mp4'],cwd=out,log=out/'concat.log')
    script=json.loads((project/'script.json').read_text(encoding='utf-8'))
    captions=subtitles(timing,out,script.get('subtitle_limit',19));make_music(out/'music-original.wav',[s['start'] for s in shots if s['kind']=='card'])
    narration=project/'voice/narration.wav'
    mix='[0:a]loudnorm=I=-16:TP=-2:LRA=7,adelay=350,apad,atrim=duration=60[v];[1:a]volume=1[b];[v][b]amix=inputs=2:normalize=0,alimiter=limit=0.90:level=false[a]'
    run(['ffmpeg','-v','error','-y','-i',narration,'-i',out/'music-original.wav','-filter_complex',mix,'-map','[a]','-ar','48000','-ac','2',out/'mix.wav'],log=out/'mix.log')
    target=out/'one-minute-final.mp4'
    run(['ffmpeg','-v','error','-y','-i','picture.mp4','-i','mix.wav','-map','0:v','-map','1:a','-vf','ass=subtitles.ass','-t','60','-c:v','libx264','-preset','medium','-crf','19','-threads','4','-c:a','aac','-b:a','192k','-movflags','+faststart',target.name],cwd=out,log=out/'final-render.log')
    return audit(project)


def audit(project):
    """Recheck an existing film without re-encoding or assuming topic identity."""
    project=Path(project).resolve();out=project/'rendered';target=out/'one-minute-final.mp4'
    timeline=json.loads((out/'timeline.json').read_text(encoding='utf-8'));shots=timeline['shots'];assets=timeline['assets']
    for asset in assets.values():
        if digest(asset['file'])!=asset['sha256']:raise ValueError('Source bytes changed after render')
    intervals=validate_ranges(shots,assets)
    timing=json.loads((project/'voice/timing.json').read_text(encoding='utf-8'))
    script=json.loads((project/'script.json').read_text(encoding='utf-8'))
    captions=subtitles(timing,out,script.get('subtitle_limit',19))
    dec=run(['ffmpeg','-v','error','-xerror','-i',target,'-map','0:v','-map','0:a','-f','null','-'],log=out/'decode.log')
    media=probe(target);write_json(out/'probe.json',media)
    volume=run(['ffmpeg','-hide_banner','-i',target,'-vn','-af','volumedetect','-f','null','-'],log=out/'volume.log').stderr
    mean=float(re.search(r'mean_volume: ([-\d.]+)',volume).group(1));peak=float(re.search(r'max_volume: ([-\d.]+)',volume).group(1))
    v=next(s for s in media['streams'] if s['codec_type']=='video')
    checks={'full_decode':not dec.stderr.strip(),'exactly_one_minute':abs(float(media['format']['duration'])-60)<.08,
            '1080p':(v['width'],v['height'])==(1920,1080),'no_source_interval_reuse':True,
            'captions_in_bounds':all(0<=c['start']<c['end']<=60 for c in captions),
            'captions_do_not_overlap':all(a['end']<=b['start']+.001 for a,b in zip(captions,captions[1:])),
            'audio_level':mean>-30 and peak<-.1,'multiple_source_assets':len(intervals)>=3}
    report={'checks':checks,'passed':all(checks.values()),'output':str(target),'sha256':digest(target),'duration':float(media['format']['duration']),
            'shots':len(shots),'video_seconds':sum(s['duration'] for s in shots if s['kind']=='video'),'card_seconds':sum(s['duration'] for s in shots if s['kind']=='card'),'document_seconds':sum(s['duration'] for s in shots if s['kind']=='document'),
            'unique_source_files':len(intervals),'repeat_seconds':0,'voice':timing['voice'],'tempo_ratio':timing['tempo_ratio'],
            'still_motion':'all cards and screenshot/quote layers: slow 3 percent push-in','community_screenshot_shots':sum(bool(s.get('community_capture')) for s in shots),
            'audio_mean_db':mean,'audio_peak_db':peak,'subjective_listening_verified':False,'publication_authorized':False,'published':False,
            'limits':['Active agent researches, writes and visually annotates; no standalone arbitrary-topic reasoning service','Source interval reuse only; not semantic duplicate detection','TTS-provided word timing, not independent forced alignment','Assess independence by original author; file count is not independent evidence count','No direct listening interface; audio checks are technical only']}
    write_json(out/'qa.json',report)
    if not report['passed']:raise ValueError('Final QA failed; see qa.json')
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('project');p.add_argument('--acquire',action='store_true');p.add_argument('--voice',action='store_true');p.add_argument('--free-online',action='store_true');a=p.parse_args()
    print(json.dumps(render(a.project,synthesize=a.voice,acquire=a.acquire,free_online=a.free_online),ensure_ascii=True,indent=2))
