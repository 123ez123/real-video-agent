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
LABELS={'screenshot':'原文截图','video':'官方演示','editorial':'中文摘要','image':'官方配图（非实测）','motion_graphic':'原创机制示意'}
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
    if stream.get('duration') not in (None, 'N/A'):
        return float(stream['duration'])
    packets=json.loads(command(['ffprobe','-v','error','-select_streams','v:0','-show_packets',
                                '-show_entries','packet=pts_time,duration_time','-of','json',path]).stdout)['packets']
    bounds=[(float(p['pts_time']),float(p['duration_time'])) for p in packets
            if p.get('pts_time') not in (None,'N/A') and p.get('duration_time') not in (None,'N/A')]
    if not bounds:raise ValueError('Cannot determine video stream duration')
    return max(t+d for t,d in bounds)-min(t for t,d in bounds)


def audit_streams(path, seconds):
    data=json.loads(command(['ffprobe','-v','error','-show_streams','-of','json',path]).stdout)
    video=next((s for s in data['streams'] if s['codec_type']=='video'),{})
    audio=next((s for s in data['streams'] if s['codec_type']=='audio'),{})
    # The planned picture is rounded up to the next full frame. The final mux
    # trims to the WAV time, so half-frame rounding may remove one trailing frame.
    expected=seconds*FPS
    frames=int(video.get('nb_frames',0))
    if frames not in (math.floor(expected),math.ceil(expected)) or video.get('codec_name')!='h264':
        raise ValueError('Encoded video frame count or codec differs from plan')
    if (audio.get('codec_name'),audio.get('profile'),audio.get('channels'),audio.get('sample_rate'))!=('aac','LC',2,'48000'):
        raise ValueError('Expected 48 kHz stereo AAC-LC delivery audio')
    if abs(float(audio['duration'])-seconds)>.025 or abs(float(video['duration'])-seconds)>1/FPS+.001:
        raise ValueError('Encoded media streams do not cover the narration')
    return {'video_frames':frames,'video_seconds':float(video['duration']),
            'audio_seconds':float(audio['duration']),'audio_sample_rate':48000,'audio_channels':2}


def number(x):
    return type(x) in (int,float) and math.isfinite(x)


def validate(project):
    root=Path(project).resolve()
    plan_hash=sha(local(root,'research/film-plan.json'));plan=read(root/'research/film-plan.json')
    if plan.get('scope')!='private-source-news-film': raise ValueError('Private film scope required')
    continuous_required=False
    channel=None
    mode=plan.get('authorization_mode','approved-audio')
    if mode=='private-draft-render':
        from .audio_workflow import validate_production_authorization
        packet,bound=validate_production_authorization(root)
        authorization=read(root/'research/production-authorization.json')
        channel=authorization.get('channel')
        continuous_required=authorization.get('requires_continuous_motion_policy') is True
        names=tuple(bound)+('research/production-authorization.json','research/film-plan.json')
        inputs={n:sha(local(root,n)) for n in names}
        if any(inputs[n]!=v for n,v in bound.items()):raise ValueError('Private inputs changed')
    elif mode=='approved-audio':
        inputs={n:sha(local(root,n)) for n in INPUTS}
        packet=require_audio_approval(root)
        promotion=read(root/'research/promotion.json')
        channel=promotion.get('channel')
        continuous_required=promotion.get('requires_continuous_motion_policy') is True
        if promotion.get('audio_packet_sha256')!=packet['sha256'] or promotion.get('audio_input_sha256')!=packet['inputs']:
            raise ValueError('Promoted audio changed')
    else:raise ValueError('Unsupported film authorization mode')
    inputs['research/film-plan.json']=plan_hash
    timing=read(root/'voice/timing.json'); brief=read(root/'brief.json')
    if timing.get('tempo_ratio')!=1: raise ValueError('Retiming not permitted')
    clauses=timing['clauses']; duration=packet['audio_seconds']
    if not clauses or [x['text'] for x in clauses]!=[x['text'] for x in brief['beats']]: raise ValueError('Brief differs from audio')
    caps=captions(timing,duration)
    frames=math.ceil(duration*FPS)
    boundaries=[0]+[round(x['raw_start']*FPS) for x in clauses[1:]]+[frames]
    if any(a>=b for a,b in zip(boundaries,boundaries[1:])): raise ValueError('Invalid beat windows')
    video_lengths={}; sources=plan['sources']; seen=set(); cursor=0; video_ranges={}
    if not plan.get('edition') or not plan.get('shots'): raise ValueError('Edition and shots required')
    for shot in plan['shots']:
        kind=shot.get('kind'); source=sources.get(shot.get('source_id'),{})
        labels=([LABELS[kind],'官网机器译文'] if kind=='screenshot' else [LABELS.get(kind)])
        if kind=='video':
            labels=[{'official_animation':'官方动态图解','screen_recording':'来源操作实录（非本方实测）'}.get(shot.get('motion_class'),'官方演示')]
        if kind not in LABELS or shot.get('label') not in labels: raise ValueError('Explicit accurate visual label required')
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
            if (kind not in ('editorial','motion_graphic') or not isinstance(ids,list) or any(not isinstance(v,str) for v in ids)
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
        if kind not in ('video','motion_graphic') and end-start>8.001: raise ValueError('Still/editorial shot exceeds 8 seconds')
        if kind=='motion_graphic':
            from .briefing_motion import validate as validate_motion
            validate_motion(shot.get('motion'))
            if end-start>30:raise ValueError('Mechanism animation must remain a short explanation')
        elif kind=='editorial':
            if not isinstance(shot.get('summary'),str) or not shot['summary'].strip(): raise ValueError('Editorial summary required')
        else:
            name=shot['path']; asset=local(root,name)
            digest=inputs[name] if name in inputs else sha(asset)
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
                if digest not in video_lengths:video_lengths[digest]=probe(asset)
                if not number(s) or s<0 or s+(z-a)/FPS>video_lengths[digest]+.001: raise ValueError('Video interval outside original')
                ranges=video_ranges.setdefault(digest,[]); e=s+(z-a)/FPS
                if any(s<b-.001 and e>aa+.001 for aa,b in ranges): raise ValueError('Video reuse/loop not permitted')
                ranges.append((s,e))
        if 'callouts' in shot:
            from .source_callouts import events
            if kind != 'video':
                raise ValueError('Source callouts require a source video')
            events(shot['callouts'], end-start)
        seen.add(i);cursor=z
    if cursor!=frames or seen!=set(range(len(clauses))): raise ValueError('Incomplete audio coverage')
    if any(sha(local(root,n))!=s for n,s in inputs.items()): raise ValueError('Inputs changed during validation')
    if channel == 'EZ':
        from .briefing_recut import check_brand, check_editorial_holds
        copy = '\n'.join(c['text'] for c in clauses)
        check_brand(copy)
        check_brand(json.dumps(plan['shots'], ensure_ascii=False), graphics=True)
        check_editorial_holds([(s['end']-s['start'], s['kind']=='video') for s in plan['shots']])
    require_continuous_motion(plan,required=continuous_required)
    coverage(plan,duration)
    return root,plan,timing,duration,caps,inputs


def require_continuous_motion(plan,*,required=False):
    policy=plan.get('continuous_motion_policy')
    if not required and policy is None:return
    if (not isinstance(policy,dict) or policy.get('scope')!='continuous-narrative-motion'
            or policy.get('independent_visual_review')!='required'
            or policy.get('style_status') not in ('existing_confirmed','user_confirmed')
            or not isinstance(policy.get('style_confirmation_note'),str) or not policy['style_confirmation_note'].strip()):
        raise ValueError('Explicit continuous motion plan and confirmed style required; pending style is sample-only')
    if plan.get('dynamic_policy') is None:raise ValueError('Continuous motion requires dynamic coverage policy')
    for shot in plan['shots']:
        if shot['kind'] not in ('video','motion_graphic'):
            raise ValueError('New continuous-motion briefs cannot use static cards or screenshots as moving footage')
        note=shot.get('motion_observation')
        if not isinstance(note,str) or not note.strip():raise ValueError('Each shot needs a non-subtitle narrative motion observation')


def coverage(plan,duration):
    """Accounting is not optical-motion or editorial-quality certification."""
    totals={'official_demo':0.,'screen_recording':0.,'official_animation':0.,'unreviewed_video':0.,'mechanism_animation':0.,'static':0.}
    policy=plan.get('dynamic_policy')
    minimum_source_video=None
    if policy is not None:
        if (not isinstance(policy,dict) or set(policy)-{'max_static_ratio','min_source_video_ratio'}
                or not number(policy.get('max_static_ratio')) or not 0<=policy['max_static_ratio']<=.2):
            raise ValueError('Dynamic policy requires max_static_ratio between 0 and 0.2')
        if 'min_source_video_ratio' in policy:
            minimum_source_video=policy['min_source_video_ratio']
            if not number(minimum_source_video) or not 0<=minimum_source_video<=1:
                raise ValueError('min_source_video_ratio must be between 0 and 1')
    for shot in plan['shots']:
        seconds=shot['end']-shot['start'];kind=shot['kind']
        if kind=='video':
            category=shot.get('motion_class','unreviewed_video')
            if category not in ('official_demo','screen_recording','official_animation','unreviewed_video'):raise ValueError('Unknown video motion class')
            note=shot.get('motion_observation')
            if policy is not None and (category=='unreviewed_video' or not isinstance(note,str) or not note.strip()):
                raise ValueError('Dynamic video requires host motion observation and category')
            if not isinstance(note,str) or not note.strip():category='unreviewed_video'
        elif kind=='motion_graphic':category='mechanism_animation'
        else:category='static'
        totals[category]+=seconds
    ratio=totals['static']/duration
    if policy is not None and ratio>policy['max_static_ratio']+.00001:raise ValueError('Static coverage exceeds dynamic plan limit')
    source_ratio=(totals['official_demo']+totals['screen_recording'])/duration
    if minimum_source_video is not None and source_ratio+.00001<minimum_source_video:
        raise ValueError('Source video coverage below the requested minimum')
    return {'seconds_by_type':totals,'static_ratio':ratio,'source_video_ratio':source_ratio,
            'dynamic_policy':policy,'motion_verified_by_renderer':False,
            'requires_actual_motion_and_pacing_review':True}


def board(shot,source,path,edition,root,dynamic=False):
    im=Image.new('RGB',(1280,720),'#11161c');d=ImageDraw.Draw(im)
    def text(x,y,value,size=23,color='#e8ede7',limit=1160):
        font=ImageFont.truetype(resolve_font(),size)
        if '\n' in value or d.textbbox((0,0),value,font=font)[2]>limit: raise ValueError('Text overflow: '+value)
        d.text((x,y),value,font=font,fill=color)
    text(40,10 if dynamic else 17,'EZ / '+shot['headline'],28 if dynamic else 30,'#d1fe17')
    multi=shot['kind'] in ('editorial','motion_graphic') and 'source_ids' in shot
    text(40,47 if dynamic else 65,shot['label']+' · EZ编辑归纳 · 多来源' if multi else shot['label']+' · '+source['author']+' · '+source['published_at'],21)
    notes=shot.get('summary',[]) if shot['kind']!='editorial' else []
    if isinstance(notes,str): notes=[notes]
    if not isinstance(notes,list) or len(notes)>2: raise ValueError('At most two summary lines')
    if dynamic:
        if notes:text(40,610,'中文摘要：'+' · '.join(notes),20,'#d1fe17')
        top,height=80,520
    else:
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
    if not dynamic:text(40,574,('多来源 / 各条来源见对应画面' if multi else urlparse(shot.get('source_url',source['url'])).netloc)+' · '+edition,19,'#a2acb6')
    if not dynamic:text(40,604,'资料解读版 / 官方资料引用 · 官方演示不等于独立实测',18,'#a2acb6')
    im.save(path)


def render(project):
    root,plan,timing,dur,caps,inputs=validate(project)
    parent=local(root,'source-film');parent.mkdir(exist_ok=True)
    out=parent/('run-'+uuid.uuid4().hex);out.mkdir()
    write(out/'film-qa.json',{'status':'rendering','inputs':inputs,'formal_film_complete':False})
    segments=[]
    for i,shot in enumerate(plan['shots']):
        image=out/f'board-{i:03}.png';board(shot,plan['sources'][shot['source_id']],image,plan['edition'],root,dynamic=plan.get('dynamic_policy') is not None)
        target=out/f'shot-{i:03}.mp4'
        end=math.ceil(dur*FPS) if abs(shot['end']-dur)<.00001 else round(shot['end']*FPS)
        count=end-round(shot['start']*FPS)
        if plan.get('continuous_motion_policy') is not None:
            from .briefing_continuous_motion import render_board
            moving_board=out/f'background-{i:03}.mp4'
            render_board(image,moving_board,count/FPS,absolute_start=shot['start'],program_duration=dur,fps=FPS)
            args=['ffmpeg','-v','error','-y','-i',moving_board]
        else:
            args=['ffmpeg','-v','error','-y','-loop','1','-framerate',FPS,'-i',image]
        if shot['kind'] in ('video','motion_graphic'):
            if shot['kind']=='motion_graphic':
                from .briefing_motion import render as render_motion
                media=out/f'mechanism-{i:03}.mp4'
                render_motion(shot['motion'],media,count/FPS,FPS,absolute_start=shot['start'],program_duration=dur)
                offset=0
            else:media=local(root,shot['path']);offset=shot['source_start']
            notes=shot.get('summary',[])
            if isinstance(notes,str):notes=[notes]
            height=454-len(notes)*30;top=105+len(notes)*30
            if plan.get('dynamic_policy') is not None:top,height=80,520
            args+=['-ss',offset,'-i',media,'-filter_complex',
                   f'[1:v]setpts=PTS-STARTPTS,scale=1200:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1200:{height}:(ow-iw)/2:(oh-ih)/2:color=0x11161c[v];[0:v][v]overlay=40:{top}:shortest=1[out]','-map','[out]']
        args+=['-frames:v',count,'-r',FPS,'-an','-c:v','libx264','-threads','2','-preset','veryfast','-crf','23','-pix_fmt','yuv420p',target]
        command(args)
        if abs(probe(target)-count/FPS)>.005:
            raise ValueError(f'Shot {i} video duration differs from planned frame count')
        segments.append(target)
    (out/'concat.txt').write_text(''.join(f"file '{p.name}'\n" for p in segments))
    command(['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',out/'concat.txt','-c','copy',out/'joined.mp4'])
    header='[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Default,Noto Sans CJK SC,30,&H00FFFFFF,&H000000FF,&H0011161C,&H0011161C,0,0,0,0,100,100,0,0,1,2,0,2,45,45,28,1\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'
    (out/'captions.ass').write_text(header+''.join(f'Dialogue: 0,{ass_time(c["start"])},{ass_time(c["end"])},Default,,0,0,0,,{escape(c["text"])}\n' for c in caps))
    from .source_callouts import events as callout_events
    with (out/'captions.ass').open('a') as track:
        for shot in plan['shots']:
            for event in callout_events(shot.get('callouts', []), shot['end']-shot['start'], shot['start']):
                track.write(event+'\n')
    target=out/'briefing-source-film.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-i','joined.mp4','-i',str(root/'voice/narration.wav'),'-vf','ass=captions.ass','-map','0:v:0','-map','1:a:0','-t',str(dur),'-c:v','libx264','-threads','2','-preset','veryfast','-crf','23','-pix_fmt','yuv420p','-c:a','aac','-profile:a','aac_low','-ac','2','-ar','48000','-b:a','192k','-movflags','+faststart',target.name],cwd=out,check=True,capture_output=True)
    command(['ffmpeg','-v','error','-xerror','-i',target,'-map','0:v:0','-map','0:a:0','-f','null','-'])
    stream_audit=audit_streams(target,dur)
    if any(sha(local(root,n))!=s for n,s in inputs.items()): raise ValueError('Inputs changed while rendering')
    report={'status':'awaiting_independent_visual_review','scope':plan['scope'],'output_file':str(target.relative_to(root)), 'output_sha256':sha(target),'inputs':inputs,'duration':dur,'streams':stream_audit,'full_decode':True,'formal_film_complete':False,'actual_listening_verified':False,'published':False,'scheduled':False,'rights_clearance_verified':False,'limits':['Sources and rights notes are provenance, not automatic legal clearance','Official demonstrations are not independent tests','Needs current-output visual review; original audio acceptance does not approve final mix'],'shots':plan['shots'],'motion_coverage':coverage(plan,dur),'authorization_mode':plan.get('authorization_mode','approved-audio'),'user_audio_acceptance':False if plan.get('authorization_mode')=='private-draft-render' else None}
    if plan.get('continuous_motion_policy') is not None:
        from .briefing_motion_style import audit_video
        report['continuous_motion_audit']=audit_video(target)
        if report['continuous_motion_audit']['errors']:report['status']='blocked_motion_quality_review'
        report['independent_visual_review_required']=True
    write(out/'film-qa.json',report);return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('project')
    print(json.dumps(render(parser.parse_args().project),ensure_ascii=False))
