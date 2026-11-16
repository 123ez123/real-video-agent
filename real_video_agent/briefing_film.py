"""Private source-news render. Never authorizes publication or formal film gates."""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
import subprocess
from urllib.parse import urlparse
import uuid
from PIL import Image, ImageDraw, ImageFont, ImageOps
from .briefing_preview import sha, read, write, captions, ass_time, escape
from .editorial_gates import require_audio_approval
from .font_resolver import resolve_font

INPUTS=('voice/narration.wav','voice/timing.json','script.json','brief.json',
        'research/promotion.json','research/audio-review.json','research/film-plan.json')
LABELS={'screenshot':'原文截图','video':'官方演示','editorial':'中文摘要','image':'官方配图（非实测）'}
FPS=25


def local(root,name):
    rel=Path(name)
    if rel.is_absolute() or '..' in rel.parts: raise ValueError('Unsafe relative path')
    path=root/rel
    if any(x.is_symlink() for x in [path,*path.parents] if x!=root.parent):
        raise ValueError('Symlink not permitted')
    if not path.resolve().is_relative_to(root): raise ValueError('Path escapes project')
    return path


def command(args):
    return subprocess.run([str(x) for x in args],check=True,capture_output=True)


def probe(path):
    data=json.loads(command(['ffprobe','-v','error','-show_streams','-show_format','-of','json',path]).stdout)
    stream=next((x for x in data['streams'] if x.get('codec_type')=='video'),None)
    if not stream: raise ValueError('Video stream missing')
    return float(data['format']['duration'])


def number(x):
    return type(x) in (int,float) and math.isfinite(x)


def validate(project):
    root=Path(project).resolve()
    inputs={n:sha(local(root,n)) for n in INPUTS}
    plan=read(root/'research/film-plan.json')
    if plan.get('scope')!='private-source-news-film': raise ValueError('Private film scope required')
    packet=require_audio_approval(root)
    promotion=read(root/'research/promotion.json')
    if promotion.get('audio_packet_sha256')!=packet['sha256'] or promotion.get('audio_input_sha256')!=packet['inputs']:
        raise ValueError('Promoted audio changed')
    timing=read(root/'voice/timing.json'); brief=read(root/'brief.json')
    if timing.get('tempo_ratio')!=1: raise ValueError('Retiming not permitted')
    clauses=timing['clauses']; duration=packet['audio_seconds']
    if not clauses or [x['text'] for x in clauses]!=[x['text'] for x in brief['beats']]: raise ValueError('Brief differs from audio')
    caps=captions(timing,duration)
    frames=math.ceil(duration*FPS)
    boundaries=[0]+[round(x['raw_start']*FPS) for x in clauses[1:]]+[frames]
    if any(a>=b for a,b in zip(boundaries,boundaries[1:])): raise ValueError('Invalid beat windows')
    sources=plan['sources']; seen=set(); cursor=0; video_ranges={}
    if not plan.get('edition') or not plan.get('shots'): raise ValueError('Edition and shots required')
    for shot in plan['shots']:
        kind=shot.get('kind'); source=sources.get(shot.get('source_id'),{})
        if kind not in LABELS or shot.get('label') not in ([LABELS[kind],'官网机器译文'] if kind=='screenshot' else [LABELS[kind]]): raise ValueError('Explicit accurate visual label required')
        for key in ('url','author','title','published_at','rights_note'):
            if not isinstance(source.get(key),str) or not source[key].strip(): raise ValueError('Source metadata missing: '+key)
        if urlparse(source['url']).scheme!='https' or not urlparse(source['url']).netloc: raise ValueError('Original HTTPS source required')
        if 'source_url' in shot and (urlparse(shot['source_url']).scheme!='https' or not urlparse(shot['source_url']).netloc): raise ValueError('Actual screenshot source URL must be HTTPS')
        i=shot.get('beat_index'); start,end=shot.get('start'),shot.get('end')
        if type(i)!=int or not 0<=i<len(clauses) or not number(start) or not number(end) or not 0<=start<end<=duration+.00001:
            raise ValueError('Invalid shot interval')
        a,z=round(start*FPS),round(end*FPS)
        if abs(end-duration)<.00001:z=frames
        if a!=cursor or z<=a or a<boundaries[i] or z>boundaries[i+1]: raise ValueError('Shots must cover beats in exact order without gaps')
        if not isinstance(shot.get('headline'),str) or not shot['headline'].strip(): raise ValueError('Headline required')
        allowed=brief['beats'][i].get('source_ids',[])
        if shot['source_id'] not in allowed: raise ValueError('Shot source not bound to beat')
        if 'source_ids' in shot:
            ids=shot['source_ids']
            if (kind!='editorial' or not isinstance(ids,list) or any(not isinstance(v,str) for v in ids)
                    or len(set(ids))<2 or len(set(ids))!=len(ids) or shot['source_id'] not in ids
                    or any(v not in allowed or v not in sources for v in ids)):
                raise ValueError('Multi-source editorial needs distinct bound sources')
            for sid in ids:
                item=sources[sid]
                if any(not isinstance(item.get(k),str) or not item[k].strip() for k in ('url','author','title','published_at','rights_note')):
                    raise ValueError('Multi-source metadata missing')
                if urlparse(item['url']).scheme!='https' or not urlparse(item['url']).netloc:
                    raise ValueError('Multi-source original HTTPS source required')
            if len({sources[sid]['url'] for sid in ids})<2:
                raise ValueError('Multi-source editorial needs distinct original sources')
        if kind!='video' and end-start>8.001: raise ValueError('Still/editorial shot exceeds 8 seconds')
        if kind=='editorial':
            if not isinstance(shot.get('summary'),str) or not shot['summary'].strip(): raise ValueError('Editorial summary required')
        else:
            name=shot['path']; asset=local(root,name)
            digest=sha(asset)
            if digest!=shot.get('sha256'): raise ValueError('Asset hash mismatch')
            inputs[name]=digest
            if kind in ('screenshot','image'):
                with Image.open(asset) as im:
                    im.load(); w,h=im.size
                crop=shot.get('crop',[0,0,w,h])
                if len(crop)!=4 or any(type(v)!=int for v in crop): raise ValueError('Pixel crop required')
                x,y,cw,ch=crop
                if min(x,y)<0 or min(cw,ch)<=0 or x+cw>w or y+ch>h: raise ValueError('Crop outside source')
            else:
                s=shot.get('source_start')
                if not number(s) or s<0 or s+(z-a)/FPS>probe(asset)+.001: raise ValueError('Video interval outside original')
                ranges=video_ranges.setdefault(digest,[]); e=s+(z-a)/FPS
                if any(s<b-.001 and e>aa+.001 for aa,b in ranges): raise ValueError('Video reuse/loop not permitted')
                ranges.append((s,e))
        seen.add(i);cursor=z
    if cursor!=frames or seen!=set(range(len(clauses))): raise ValueError('Incomplete audio coverage')
    if any(sha(local(root,n))!=s for n,s in inputs.items()): raise ValueError('Inputs changed during validation')
    return root,plan,timing,duration,caps,inputs


def board(shot,source,path,edition,root):
    im=Image.new('RGB',(1280,720),'#11161c');d=ImageDraw.Draw(im)
    def text(x,y,value,size=23,color='#e8ede7',limit=1160):
        font=ImageFont.truetype(resolve_font(),size)
        if '\n' in value or d.textbbox((0,0),value,font=font)[2]>limit: raise ValueError('Text overflow: '+value)
        d.text((x,y),value,font=font,fill=color)
    text(40,17,'EZ / '+shot['headline'],30,'#d1fe17')
    multi=shot['kind']=='editorial' and 'source_ids' in shot
    text(40,65,'中文摘要 · EZ编辑归纳 · 多来源' if multi else shot['label']+' · '+source['author']+' · '+source['published_at'],21)
    notes=shot.get('summary',[]) if shot['kind']!='editorial' else []
    if isinstance(notes,str): notes=[notes]
    if not isinstance(notes,list) or len(notes)>2: raise ValueError('At most two summary lines')
    for j,note in enumerate(notes):text(40,102+j*29,'中文摘要：'+note,23,'#d1fe17')
    top=105+len(notes)*30; height=454-len(notes)*30
    if shot['kind'] in ('screenshot','image'):
        with Image.open(local(root,shot['path'])) as original:
            original=original.convert('RGB');x,y,w,h=shot.get('crop',[0,0,*original.size])
            content=ImageOps.contain(original.crop((x,y,x+w,y+h)),(1200,height))
            im.paste(content,(40+(1200-content.width)//2,top+(height-content.height)//2))
    elif shot['kind']=='editorial':
        text(70,225,shot['summary'],32,limit=1100)
        text(70,300,'编辑说明，不是产品界面或实测结果',23,'#a2acb6')
    text(40,574,('多来源 / 各条来源见对应画面' if multi else urlparse(shot.get('source_url',source['url'])).netloc)+' · '+edition,19,'#a2acb6')
    text(40,604,'资料解读版 / 官方资料引用 · 官方演示不等于独立实测',18,'#a2acb6')
    im.save(path)


def render(project):
    root,plan,timing,dur,caps,inputs=validate(project)
    parent=local(root,'source-film');parent.mkdir(exist_ok=True)
    out=parent/('run-'+uuid.uuid4().hex);out.mkdir()
    write(out/'film-qa.json',{'status':'rendering','inputs':inputs,'formal_film_complete':False})
    segments=[]
    for i,shot in enumerate(plan['shots']):
        image=out/f'board-{i:03}.png';board(shot,plan['sources'][shot['source_id']],image,plan['edition'],root)
        target=out/f'shot-{i:03}.mp4'
        end=math.ceil(dur*FPS) if abs(shot['end']-dur)<.00001 else round(shot['end']*FPS)
        count=end-round(shot['start']*FPS)
        args=['ffmpeg','-v','error','-y','-loop','1','-framerate',FPS,'-i',image]
        if shot['kind']=='video':
            notes=shot.get('summary',[])
            if isinstance(notes,str):notes=[notes]
            height=454-len(notes)*30;top=105+len(notes)*30
            args+=['-ss',shot['source_start'],'-i',local(root,shot['path']),'-filter_complex',
                   f'[1:v]setpts=PTS-STARTPTS,scale=1200:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1200:{height}:(ow-iw)/2:(oh-ih)/2:color=0x11161c[v];[0:v][v]overlay=40:{top}:shortest=1[out]','-map','[out]']
        args+=['-frames:v',count,'-r',FPS,'-an','-c:v','libx264','-threads','2','-preset','veryfast','-crf','23','-pix_fmt','yuv420p',target]
        command(args);segments.append(target)
    (out/'concat.txt').write_text(''.join(f"file '{p.name}'\n" for p in segments))
    command(['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',out/'concat.txt','-c','copy',out/'joined.mp4'])
    header='[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Default,Noto Sans CJK SC,30,&H00FFFFFF,&H000000FF,&H0011161C,&H0011161C,0,0,0,0,100,100,0,0,1,2,0,2,45,45,28,1\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'
    (out/'captions.ass').write_text(header+''.join(f'Dialogue: 0,{ass_time(c["start"])},{ass_time(c["end"])},Default,,0,0,0,,{escape(c["text"])}\n' for c in caps))
    target=out/'briefing-source-film.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-i','joined.mp4','-i',str(root/'voice/narration.wav'),'-vf','ass=captions.ass','-map','0:v:0','-map','1:a:0','-t',str(dur),'-c:v','libx264','-threads','2','-preset','veryfast','-crf','23','-c:a','aac','-b:a','192k','-movflags','+faststart',target.name],cwd=out,check=True,capture_output=True)
    command(['ffmpeg','-v','error','-i',target,'-f','null','-'])
    actual=probe(target)
    if abs(actual-dur)>.12: raise ValueError('Rendered coverage duration mismatch')
    if any(sha(local(root,n))!=s for n,s in inputs.items()): raise ValueError('Inputs changed while rendering')
    report={'status':'awaiting_independent_visual_review','scope':plan['scope'],'output_file':str(target.relative_to(root)), 'output_sha256':sha(target),'inputs':inputs,'duration':dur,'full_decode':True,'formal_film_complete':False,'actual_listening_verified':False,'published':False,'scheduled':False,'rights_clearance_verified':False,'limits':['Sources and rights notes are provenance, not automatic legal clearance','Official demonstrations are not independent tests','Needs current-output visual review; original audio acceptance does not approve final mix'],'shots':plan['shots']}
    write(out/'film-qa.json',report);return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('project')
    print(json.dumps(render(parser.parse_args().project),ensure_ascii=False))
