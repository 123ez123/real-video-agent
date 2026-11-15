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
import unicodedata

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .download_support import digest, write_json
from .fish_voice import _text_units
from .minute_voice import prepare, write_wav

BG='#101113';WHITE='#f1f2ed';MUTED='#a5a8a5';ACCENT='#d1fe17';TEAL='#d1fe17'
THEMES={'electric_lime':dict(bg=BG,white=WHITE,muted=MUTED,accent=ACCENT,teal=TEAL),
        'warm_amber':dict(bg='#101719',white='#f5f2e9',muted='#aab8b7',accent='#f2b357',teal='#7ed8c4')}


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


def graphic(shot,index,total,path, *, screenshot_layer=True, headline_layer=True):
    palette=THEMES.get(shot.get('theme','electric_lime'))
    if palette is None:raise ValueError('Unknown editorial theme')
    BG,WHITE,MUTED,ACCENT,TEAL=(palette[k] for k in ('bg','white','muted','accent','teal'))
    if shot.get('mode') in ('immersive','quote','silent_demo'):
        im=Image.new('RGBA',(1920,1080),(0,0,0,0));d=ImageDraw.Draw(im)
        label=shot.get('footage_label','官方无声演示 · 观察动作') if shot.get('mode')=='silent_demo' else '原片原声 · 暂停解说'
        d.rounded_rectangle((54,38,70+d.textlength(label,font=font(23,True))+18,80),radius=8,fill=(10,14,16,165))
        text(d,(70,44),label,23,ACCENT,True)
        text(d,(70,1004),shot['credit'],20,WHITE)
        translation=(shot.get('quote_evidence') or {}).get('translation')
        if shot.get('mode')=='quote' and translation:
            lines=translation.splitlines()
            f=font(42,True)
            if not 1<=len(lines)<=2 or any(not line.strip() or f.getlength(line)>1450 for line in lines):
                raise ValueError('Original quote translation needs one or two readable lines')
            height=62*len(lines)
            d.rounded_rectangle((215,958-height,1705,968),radius=14,fill=(8,12,13,220))
            for n,line in enumerate(lines):
                d.text((960,968-height+n*62),line,font=f,fill=WHITE,anchor='mt')
        im.save(path);return
    card=shot['kind']=='card'
    im=Image.new('RGBA',(1920,1080),BG if card or shot['kind']=='document' else (0,0,0,0));d=ImageDraw.Draw(im)
    if not card:
        # Gentle top and bottom masks leave the action area unobscured.
        for y in range(180):
            d.line((0,y,1919,y),fill=(5,12,15,int(180*(1-y/180))))
        for y in range(830,1080):
            d.line((0,y,1919,y),fill=(5,12,15,int(190*(y-830)/250)))
    d.rectangle((62,40,68,67),fill=ACCENT)
    text(d,(82,36),shot.get('brand','一分钟 · 看懂 AI'),23,WHITE,True)
    text(d,(420,39),shot['phase'],20,TEAL,True)
    if card:text(d,(1380,40),shot.get('label','真实素材 / 来源核验'),20,MUTED)
    if not card:
        if headline_layer:draw_headline(d,shot)
        if shot['kind']=='reviewed_still':
            from .reviewed_visuals import reviewed_still_label
            visual=shot['reviewed_visual']
            d.rounded_rectangle((55,884,1020,938),radius=9,fill=(16,17,19,220))
            text(d,(72,899),reviewed_still_label(visual),23,WHITE)
        elif not (shot.get('community_capture') and shot.get('evidence_design')=='clear'):
            if shot['kind']=='video':
                right=min(1850,round(font(23).getlength(shot['credit']))+88)
                d.rounded_rectangle((60,894,right,938),radius=7,fill=(16,17,19,225))
            text(d,(72,899),shot['credit'],23,WHITE)
        if shot.get('footage_label'):
            label=shot['footage_label']
            label_width=min(680,round(font(20).getlength(label))+28)
            x=1855-label_width
            d.rounded_rectangle((x,36,1855,72),radius=7,fill=(16,17,19,200))
            text(d,(x+14,40),label,20,MUTED)
        if shot.get('quote'):
            q=shot['quote'];d.rounded_rectangle((1100,330,1850,740),radius=20,fill=(12,20,27,239))
            text(d,(1140,362),q.get('label','社区反馈 · 中文摘要'),27,TEAL,True)
            for j,line in enumerate(q['lines']):text(d,(1140,427+j*62),line,38,WHITE,True)
            text(d,(1140,665),q['author'],25,MUTED)
        if shot.get('community_capture') and shot.get('evidence_design')=='clear':
            from .editorial_design import evidence_layout, draw_evidence_chrome
            c=shot['community_capture'];screen=capture_plane(shot);x,y=capture_origin(shot,screen)
            layout=evidence_layout(shot,screen.size,(x,y),font_factory=font,palette=palette,
                source_note=c.get('source_note','作者报告 · 未独立复现'))
            draw_evidence_chrome(im,layout,font_factory=font)
            if screenshot_layer:im.alpha_composite(screen.convert('RGBA'),(x,y))
        elif shot.get('community_capture'):
            c=shot['community_capture']
            summary_lines,_=screenshot_text_layout(c['summary'])
            panel_width=1600 if shot['kind']=='document' else 1020
            screen=capture_plane(shot)
            x,y=capture_origin(shot,screen)
            if shot['kind']=='document':panel_width=screen.width
            panel_bottom=min(844,y+screen.height+38+len(summary_lines)*45)
            d.rounded_rectangle((x-18,y-65,x+panel_width+18,panel_bottom),radius=18,fill=(8,14,22,244))
            text(d,(x,y-49),'原帖  /  '+c['author']+'  /  '+c['date'],23,TEAL,True)
            if screenshot_layer:im.alpha_composite(screen.convert('RGBA'),(x,y))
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
    # Chapter marks use measured whole-film time, not a count of render pieces.
    d.rectangle((70,1054,1850,1057),fill='#2d4142')
    progress=shot.get('film_progress',(index+1)/total)
    d.rectangle((70,1054,70+int(1780*progress),1057),fill=ACCENT)
    for mark in shot.get('chapter_marks',[]):
        x=70+int(1780*mark);d.rectangle((x,1050,x+2,1061),fill=WHITE)
    im.save(path)


def draw_headline(draw,shot):
    palette=THEMES[shot.get('theme','electric_lime')]
    headline=shot.get('headline','')
    if headline and shot.get('kind') in ('video','reviewed_still'):
        # A shallow full-width gradient cannot protect text over white app UIs.
        # Bound the plate to the headline so the main footage stays visible.
        right=min(1850,round(font(46,True).getlength(headline))+88)
        draw.rounded_rectangle((55,101,right,173),radius=10,fill=(16,17,19,235))
    text(draw,(70,109),headline,46,palette['white'],True)
    emphasis=shot.get('headline_accent')
    if emphasis:
        if emphasis not in headline:raise ValueError('Headline emphasis must occur in the headline')
        text(draw,(70+font(46,True).getlength(headline.split(emphasis,1)[0]),109),emphasis,46,palette['accent'],True)


def headline_graphic(shot,path):
    im=Image.new('RGBA',(1920,1080),(0,0,0,0))
    draw_headline(ImageDraw.Draw(im),shot)
    if shot.get('takeaway'):
        from .closing_design import draw_takeaway
        draw_takeaway(im,shot,font_factory=font,palette=THEMES[shot.get('theme','electric_lime')])
    im.save(path)


def headline_filter(shot):
    """Four-frame title entrance, once per clause; evidence/chrome stay fixed."""
    return 'format=rgba'+(',fade=t=in:st=0:d=0.133333:alpha=1' if shot.get('headline_enter') else '')


def stamp(s):
    ticks=round(s*100);return f'{ticks//360000}:{ticks//6000%60:02}:{ticks//100%60:02}.{ticks%100:02}'


def caption_chunks(text_value,limit=19, *, lexical=False):
    pieces=[p for p in re.split(r'(?<=[，。！？：；])',text_value) if p]
    result=[]
    for p in pieces:
        while len(p)>limit:
            cut=limit
            boundaries=None
            if lexical:
                import jieba
                tokens=list(jieba.tokenize(p,HMM=False))
                boundaries=[end for _,start,end in tokens if end<=limit]
                cut=max(boundaries,default=limit)
                if len(p)-cut<4:
                    cut=max((end for end in boundaries if end<=len(p)-4),default=cut)
            # Keep quantities such as 六个月 / 7,137人 readable as one unit.
            quantities=r'[零〇一二两三四五六七八九十百千万亿\d]+(?:[,，.][\d]+)*(?:多|余)?(?:个)?(?:小时|分钟|秒钟|个月|月|年|天|周|名|人|次|秒|分|项|个|%)'
            for match in re.finditer(quantities,p):
                if match.start()<cut<match.end() and match.end()-match.start()<=limit:
                    cut=match.start() if match.start()>0 else match.end()
                    break
            result.append(p[:cut]);p=p[cut:]
        if p:result.append(p)
    return result


def fish_caption_rows(clause,limit):
    """Keep measured words intact when placing caption breaks."""
    text=clause['text']
    _,spoken_offsets=_text_units(text)
    if not spoken_offsets:
        return []
    words=clause.get('words',[])
    covered=set()
    previous_char=0
    previous_time=clause['start']
    for word in words:
        char_start,char_end=word['char_start'],word['char_end']
        start,end=word['start'],word['end']
        if not (previous_char<=char_start<char_end<=len(text) and previous_time<=start<end<=clause['end']):
            raise ValueError('Fish subtitle has invalid word or character timestamps')
        covered.update(range(char_start,char_end))
        previous_char,previous_time=char_end,end
    if not covered.issuperset(spoken_offsets):
        raise ValueError('Fish subtitle is missing timestamps for spoken text')

    rows=[];part_start=0;candidate_end=0;word_index=0
    for part in caption_chunks(text,limit,lexical=True):
        candidate_end+=len(part)
        if candidate_end<=part_start:
            continue
        part_end=candidate_end
        first_word=word_index
        while word_index<len(words) and words[word_index]['char_start']<part_end:
            part_end=max(part_end,words[word_index]['char_end'])
            word_index+=1
        if first_word<word_index:
            while part_end<len(text) and unicodedata.category(text[part_end]) in ('Pe','Pf'):
                part_end+=1
            rows.append(dict(start=words[first_word]['start'],end=words[word_index-1]['end'],
                             text=text[part_start:part_end]))
        elif rows:
            if word_index<len(words):
                part_end=next((index for index in range(part_start,part_end)
                               if unicodedata.category(text[index]) in ('Ps','Pi')),part_end)
            rows[-1]['text']+=text[part_start:part_end]
        else:
            continue
        part_start=part_end
    return rows


def capture_plane(shot):
    """Opaque evidence plane, inset so a 3% push never crops original text.

    Chrome is rendered separately and never enters the animation filter. The
    group reserves one height even when adjacent narration summaries change.
    """
    c=shot['community_capture']
    with Image.open(c['path']) as original:
        screen=original.convert('RGB')
    if c.get('crop'):screen=screen.crop(c['crop'])
    max_width=1600 if shot['kind']=='document' else 1020
    _,height=screenshot_text_layout(c['summary'])
    max_height=shot.get('motion_panel_height',height)+(70 if shot['kind']=='document' else 0)
    factor=min(max_width/screen.width,max_height/screen.height)
    width=max(2,int(screen.width*factor)//2*2)
    height=max(2,int(screen.height*factor)//2*2)
    plane=Image.new('RGB',(width,height),(8,14,22))
    factor=min(width*.96/screen.width,height*.96/screen.height)
    screen=screen.resize((max(1,round(screen.width*factor)),max(1,round(screen.height*factor))),Image.Resampling.LANCZOS)
    plane.paste(screen,((width-screen.width)//2,(height-screen.height)//2))
    return plane


def capture_origin(shot,plane):
    return ((1920-plane.width)//2,260) if shot['kind']=='document' else (60,330)


def assign_motion_groups(shots):
    """Give contiguous identical evidence one absolute clock, across clauses.

    Geometry changes (document vs inset video) intentionally start a new group;
    headlines, summaries, background cuts and clause IDs do not reset motion.
    """
    groups=[];last_key=None
    for i,shot in enumerate(shots):
        c=shot.get('community_capture')
        if c:
            actual=digest(c['path'])
            if c.get('sha256') and c['sha256']!=actual:raise ValueError('Screenshot changed after review')
            c['sha256']=actual
            key=(actual,tuple(c.get('crop') or ()),shot['kind'])
        elif shot.get('kind')=='reviewed_still':
            from .reviewed_visuals import actual_crop_bounds, validate_reviewed_still
            visual=validate_reviewed_still(shot)
            key=(visual['sha256'],actual_crop_bounds(visual['path'],visual.get('crop')),shot['kind'])
        else:key=('single',i)
        contiguous=bool(i and shots[i-1]['end_frame']==shot['start_frame'])
        if key!=last_key or not contiguous:groups.append([])
        groups[-1].append(shot);last_key=key
    for index,group in enumerate(groups):
        first=group[0]['start_frame'];last=group[-1]['end_frame']
        if last<=first:raise ValueError('Motion group needs positive frame count')
        heights=[screenshot_text_layout(s['community_capture']['summary'])[1] for s in group if s.get('community_capture')]
        for shot in group:
            shot.update(motion_group_id=index,motion_group_frames=last-first,motion_offset_frames=shot['start_frame']-first)
            if heights:shot['motion_panel_height']=min(heights)
    return shots


def still_motion_filter(frames, *, alpha=False, offset_frames=0, size=(1920,1080)):
    """Fixed geometry and an absolute frame clock prevent segment-boundary jumps.

    Dynamic scale -> crop -> overlay renegotiates geometry at each segment's
    first frame. Supersampled fixed-size zoompan instead keeps output dimensions
    constant and reduces integer crop rounding to eighth-output-pixel steps.
    """
    if not isinstance(frames,int) or frames<=0:raise ValueError('Motion needs positive integer frame count')
    if not isinstance(offset_frames,int) or not 0<=offset_frames<frames:raise ValueError('Motion offset outside group')
    if alpha:raise ValueError('Animate an opaque image plane; keep transparent chrome fixed')
    width,height=size
    if any(not isinstance(v,int) or v<=0 for v in size):raise ValueError('Motion dimensions must be positive integers')
    return (f"scale={width*8}:{height*8}:flags=lanczos,format=yuv444p,"
            f"zoompan=z='1+0.03*(on+{offset_frames})/{max(1,frames-1)}':"
            f"x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={width}x{height}:fps=30,setsar=1,format=yuv420p")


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
        if timing.get('provider')=='fish':
            for row in fish_caption_rows(c,limit):
                if rows and row['start']<rows[-1]['end']:
                    raise ValueError('Fish subtitle timestamps overlap')
                row['text']=row['text'].strip().replace('\\','').replace('{','').replace('}','')
                rows.append(row)
            continue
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


def make_music(path,shot_starts,duration=60):
    """Original quiet electronic bed, generated locally; no borrowed song."""
    sr=48000;t=np.arange(round(sr*duration))/sr;audio=np.zeros(len(t),dtype=np.float32)
    # Very soft sustained tones, sparse plucks, and chapter cues.
    for i,f in enumerate([130.8128,155.5635,195.9977]):
        audio+=(.0035*np.sin(2*np.pi*f*t)+.001*np.sin(2*np.pi*f*2*t))*(.65+.35*np.sin(2*np.pi*.06*t+i))
    for n,start in enumerate(np.arange(.3,duration-1,1.2)):
        a=int(start*sr);length=min(int(sr*.55),len(t)-a);z=np.arange(length)/sr
        f=[261.6256,311.127,391.9954,466.1638][n%4]
        audio[a:a+length]+=.006*np.sin(2*np.pi*f*z)*np.exp(-8*z)
    for start in shot_starts:
        a=int(start*sr);length=min(int(sr*.08),len(t)-a);z=np.arange(length)/sr
        audio[a:a+length]+=.009*np.sin(2*np.pi*(950*z-900*z*z))*np.exp(-65*z)
    audio*=np.minimum(1,t/1.2)*np.minimum(1,(duration-t)/1.5)
    write_wav(path,audio)


def validate_ranges(shots,assets):
    from .source_audio import reviewed_source_duration
    intervals={}
    for shot in shots:
        if not math.isfinite(shot['duration']) or shot['duration']<=0:raise ValueError('Shot duration must be positive and finite')
        if shot['kind']=='document':
            c=shot.get('community_capture',{})
            if not c.get('sha256') or digest(c['path'])!=c['sha256']:raise ValueError('Document source changed after review')
            if shot['duration']>8:raise ValueError('Document shot exceeds reading budget')
        if shot['kind']!='video':continue
        asset=assets[shot['asset']];start=shot['source_start'];end=start+reviewed_source_duration(shot)
        if not math.isfinite(start) or start<0 or end>asset['duration_seconds']+.02:raise ValueError('Source range exceeds verified media')
        if not shot.get('review_note'):raise ValueError('Explicit visual review note required')
        for a,b in intervals.get(asset['sha256'],[]):
            if max(start,a)<min(end,b)-.001:raise ValueError('Repeated source interval rejected; acquire or rewrite instead')
        intervals.setdefault(asset['sha256'],[]).append((start,end))
    if sum(s['duration'] for s in shots if s['kind']=='document')>14:raise ValueError('Too much document-only screen time')
    from .reviewed_visuals import validate_reviewed_sequence
    validate_reviewed_sequence(shots)
    return intervals


def source_video_filter(shot):
    """Keep model labels in view; optionally rearrange a reviewed stacked comparison."""
    background = shot.get('background_style')
    if background not in (None, 'black', 'blur', 'blurred_source'):
        raise ValueError('Unknown source background style; use black or blurred_source')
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
        return ''.join(chunks)+'[c0][c1]hstack=inputs=2,pad=1920:1080:80:310:color=0x101719,setsar=1,fps=30,setpts=PTS-STARTPTS[v];'
    if background in ('blur', 'blurred_source') and not shot.get('community_capture'):
        return '[0:v]split=2[bg][fg];[bg]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=30:2,eq=brightness=-0.22:saturation=0.5[b];[fg]scale=1920:1080:force_original_aspect_ratio=decrease:force_divisible_by=2[f];[b][f]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,setpts=PTS-STARTPTS[v];'
    if layout=='stacked_to_side_by_side' and not shot.get('community_capture'):
        prefix='[0:v]split=2[upper][lower];[upper]crop=iw:ih/2:0:0[u];[lower]crop=iw:ih/2:0:ih/2[l];[u][l]hstack=inputs=2[paired];[paired]'
    if shot.get('community_capture'):
        scale='scale=750:540:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1920:1080:1100:300:color=0x101719'
    elif shot.get('takeaway'):
        # The closing judgment needs its own space above the supporting footage.
        scale='scale=1760:610:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1920:1080:(ow-iw)/2:260:color=0x101719'
    elif layout:
        scale='scale=1760:610:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1920:1080:(ow-iw)/2:260:color=0x101719'
    else:
        scale='scale=1920:1080:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1920:1080:(ow-iw)/2:(oh-ih)/2'
    # Seeking may leave the first decoded frame at +1/30s. Framesync would then
    # consume an evidence frame before the first output frame, advancing its
    # supposedly absolute motion clock. Normalize after fps in every layout.
    return prefix+scale+',setsar=1,fps=30,setpts=PTS-STARTPTS[v];'


def video_composite_filter(shot,motion=None):
    """Keep source, fixed chrome, moving evidence and title entrance separate."""
    from .source_framing import apply_reviewed_crop
    graph=apply_reviewed_crop(source_video_filter(shot),shot)
    picture='v'
    if 'source_duration' in shot:
        from .source_audio import reviewed_source_duration
        source_duration=reviewed_source_duration(shot)
        # Trim BEFORE fps/crop so the last output frame cannot sample beyond
        # the reviewed source. Clone only the fractional final output frame.
        graph=(f'[0:v]trim=duration={source_duration:.12g},setpts=PTS-STARTPTS[reviewedsource];'
               +graph.replace('[0:v]','[reviewedsource]',1))
        frames=round(shot['duration']*30)
        graph+=f'[v]tpad=stop=1:stop_mode=clone,trim=end_frame={frames}[quantized];'
        picture='quantized'
    if hold:=shot.get('tail_picture_hold_frames'):
        moving=shot['end_frame']-shot['start_frame']-hold
        graph+=f'[{picture}]trim=end_frame={moving},tpad=stop={hold}:stop_mode=clone[quote];'
        picture='quote'
    graph+=f'[{picture}][1:v]overlay=0:0:shortest=1[b];'
    if motion:
        graph+=f'[2:v]{motion}[s];[b][s]overlay=60:330:shortest=1[base];'
        title_input=3;base='base'
    else:title_input=2;base='b'
    return graph+f'[{title_input}:v]{headline_filter(shot)}[title];[{base}][title]overlay=0:0:shortest=1,format=yuv420p[out]'


def intermediate_video_options():
    """Keep evidence edges intact until the single final delivery encode."""
    return ['-an','-c:v','libx264','-preset','veryfast','-crf','0','-threads','4']


def intro_overlay_input(project, overlay, total_frames):
    if overlay.get('background', 'source') not in ('source', 'blur', 'dark'):
        raise ValueError('Intro background must be source, blur or dark')
    path = (project / overlay['path']).resolve()
    if not path.is_relative_to(project) or not path.is_file() or digest(path) != overlay['sha256']:
        raise ValueError('Intro overlay is missing or changed')
    start_frame = overlay['start_frame']
    frames = overlay['duration_frames']
    if type(start_frame) is not int or type(frames) is not int or not 0 <= start_frame < start_frame + frames <= total_frames:
        raise ValueError('Intro overlay is outside the film timeline')
    media = probe(path)
    video = next((stream for stream in media['streams'] if stream['codec_type'] == 'video'), {})
    if (len(media['streams']) != 1 or video.get('codec_name') != 'vp9'
            or video.get('tags', {}).get('ALPHA_MODE') != '1'
            or (video.get('width'), video.get('height')) != (1920, 1080)
            or video.get('r_frame_rate') != '30/1'
            or abs(float(media['format']['duration']) - frames / 30) > .02):
        raise ValueError('Intro overlay must be a silent 1080p30 VP9 clip with alpha and matching duration')
    return path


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
    duration=plan.get('duration_seconds',60);total_frames=round(duration*30)
    shots=[];clauses=timing['clauses'];bounds=[0]+[c['start']-.045 for c in clauses[1:]]+[duration]
    for section in plan['sections']:
        index=section['clause'];start=section.get('start_frame',round(bounds[index]*30))/30;end=section.get('end_frame',round(bounds[index+1]*30))/30
        parts=section['shots'];weights=sum(s.get('weight',1) for s in parts)
        first_frame=round(start*30);last_frame=round(end*30);acc=0
        explicit=any('duration_frames' in s for s in parts)
        if explicit and (any(not isinstance(s.get('duration_frames'),int) or s['duration_frames']<=0 for s in parts) or
                         sum(s.get('duration_frames',0) for s in parts)!=last_frame-first_frame):
            raise ValueError('Explicit shot durations must be positive integer frames exactly covering their narrated clause')
        explicit_begin=first_frame
        for n,shot in enumerate(parts):
            if explicit:
                begin=explicit_begin;stop=begin+shot['duration_frames'];explicit_begin=stop
            else:
                acc+=shot.get('weight',1)
                stop=last_frame if n==len(parts)-1 else round(first_frame+(last_frame-first_frame)*acc/weights)
                begin=round(start*30) if n==0 else shots[-1]['end_frame']
            shots.append({**plan.get('style',{}),**shot,'clause':index,'start_frame':begin,'end_frame':stop,'start':begin/30,'end':stop/30,'duration':(stop-begin)/30,
                          'motion_group_frames':last_frame-first_frame,'motion_offset_frames':begin-first_frame})
    if shots[0]['start_frame']!=0 or shots[-1]['end_frame']!=total_frames or any(s['end_frame']!=shots[i+1]['start_frame'] for i,s in enumerate(shots[:-1])):
        raise ValueError('Timeline must exactly cover the planned continuous frames')
    assign_motion_groups(shots)
    for shot in shots:
        shot['film_progress']=shot['end_frame']/total_frames
        shot['chapter_marks']=[c['start_frame']/total_frames for c in plan.get('chapters',[])[1:]]
    for i,shot in enumerate(shots):
        shot['headline_enter']=shot['kind']=='video' and (i==0 or shot['clause']!=shots[i-1]['clause'])
    intervals=validate_ranges(shots,assets)
    out=project/'rendered';out.mkdir(exist_ok=True)
    from .storage_budget import render_storage_check
    write_json(out/'storage-preflight.json',render_storage_check(project,duration))
    intro = plan.get('intro_overlay')
    intro_path = intro_overlay_input(project, intro, total_frames) if intro is not None else None
    write_json(out/'timeline.json',{'duration_seconds':duration,'shots':shots,'assets':{k:{x:d.get(x) for x in ('page_url','file','sha256','duration_seconds')} for k,d in assets.items()},
        'reviewed_stills':[s['reviewed_visual'] for s in shots if s['kind']=='reviewed_still'],
        'source_repeated_seconds':0,'review':'agent visual sampling, not human approval',
        **({'intro_overlay': intro} if intro is not None else {}),
        **({'source_breakdown_url':plan['source_breakdown_url']} if 'source_breakdown_url' in plan else {})})
    if plan.get('chapters'):write_json(out/'chapters.json',{'chapters':plan['chapters']})
    for i,shot in enumerate(shots):
        if shot['kind']=='chapter_title':
            from .chapter_motion import render_title
            target=out/f'shot-{i:03}.mp4'
            cache=render_title(shot['title'],target,brand=shot.get('brand','真实素材 · 看懂 AI'))
            write_json(out/f'shot-{i:03}-cache-status.json',cache)
            print(f'render {i+1}/{len(shots)} chapter animation ({shot["duration"]:.2f}s)',flush=True)
            continue
        overlay=out/f'graphic-{i:03}.png';graphic(shot,i,len(shots),overlay,screenshot_layer=False,headline_layer=shot['kind']!='video')
        title_path=out/f'title-{i:03}.png'
        if shot['kind']=='video':headline_graphic(shot,title_path)
        target=out/f'shot-{i:03}.mp4';frames=shot['end_frame']-shot['start_frame']
        capture=shot.get('community_capture')
        if capture:
            plane=capture_plane(shot);plane_path=out/f'evidence-{i:03}.png';plane.save(plane_path)
            motion=still_motion_filter(shot['motion_group_frames'],offset_frames=shot['motion_offset_frames'],size=plane.size)
            if shot['kind']=='document':
                x,y=capture_origin(shot,plane)
                args=['ffmpeg','-v','error','-y','-loop','1','-framerate','30','-i',overlay,
                      '-loop','1','-framerate','30','-i',plane_path,
                      '-filter_complex',f'[1:v]{motion}[s];[0:v][s]overlay={x}:{y}:shortest=1,format=yuv420p[out]',
                      '-map','[out]','-frames:v',frames]
            else:
                args=['ffmpeg','-v','error','-y','-ss',shot['source_start'],'-i',assets[shot['asset']]['file'],
                      '-loop','1','-framerate','30','-i',overlay,'-loop','1','-framerate','30','-i',plane_path,
                      '-loop','1','-framerate','30','-i',title_path,
                      '-filter_complex',video_composite_filter(shot,motion),
                      '-map','[out]','-frames:v',frames]
        elif shot['kind']=='card':
            args=['ffmpeg','-v','error','-y','-loop','1','-framerate','30','-i',overlay,'-vf',still_motion_filter(frames),'-frames:v',frames]
        elif shot['kind']=='reviewed_still':
            from .reviewed_visuals import actual_crop_bounds, validate_reviewed_still
            visual=validate_reviewed_still(shot)
            left,top,right,bottom=actual_crop_bounds(visual['path'],visual.get('crop'))
            crop_filter=f'crop={right-left}:{bottom-top}:{left}:{top},' if visual.get('crop') else ''
            if visual.get('presentation')=='full_bleed':
                motion=(f'scale=1920:1080:force_original_aspect_ratio=increase:force_divisible_by=2,crop=1920:1080,'+
                        still_motion_filter(shot['motion_group_frames'],offset_frames=shot['motion_offset_frames'],size=(1920,1080)))
                image_position=''
            else:
                has_headline=bool(shot.get('headline'))
                plane_y=230 if has_headline else 120
                plane_height=620 if has_headline else 730
                motion=(f"scale=1760:{plane_height}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                        f"pad=1760:{plane_height}:(ow-iw)/2:(oh-ih)/2:color=0x101719,"
                        +still_motion_filter(shot['motion_group_frames'],offset_frames=shot['motion_offset_frames'],size=(1760,plane_height)))
                image_position=f',pad=1920:1080:80:{plane_y}:color=0x101719'
            args=['ffmpeg','-v','error','-y','-loop','1','-framerate','30','-i',visual['path'],
                  '-loop','1','-framerate','30','-i',overlay,
                  '-filter_complex',f'[0:v]{crop_filter}{motion}{image_position}[still];[still][1:v]overlay=0:0:shortest=1,format=yuv420p[out]',
                  '-map','[out]','-frames:v',frames]
        else:
            args=['ffmpeg','-v','error','-y','-ss',shot['source_start'],'-i',assets[shot['asset']]['file'],'-loop','1','-framerate','30','-i',overlay,
                  '-loop','1','-framerate','30','-i',title_path,
                  '-filter_complex',video_composite_filter(shot),
                  '-map','[out]','-frames:v',frames]
        args+=intermediate_video_options()+[target]
        from .render_cache import cached_render, signature_for_command
        cache=cached_render(target,signature_for_command(args),lambda _:run(args,log=out/f'shot-{i:03}.log'))
        write_json(out/f'shot-{i:03}-cache-status.json',cache)
        print(f'render {i+1}/{len(shots)} ({shot["duration"]:.2f}s)',flush=True)
    (out/'concat.txt').write_text(''.join(f"file 'shot-{i:03}.mp4'\n" for i in range(len(shots))),encoding='utf-8')
    run(['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i','concat.txt','-c','copy','picture.mp4'],cwd=out,log=out/'concat.log')
    script=json.loads((project/'script.json').read_text(encoding='utf-8'))
    captions=subtitles(timing,out,script.get('subtitle_limit',19));make_music(out/'music-original.wav',[s['start'] for s in shots if s['kind']=='card'],duration)
    from .source_audio import mix_editorial_audio
    mix_editorial_audio(project,out,timing,shots,assets,duration)
    target=out/'one-minute-final.mp4'
    args = ['ffmpeg','-v','error','-y','-i','picture.mp4','-i','mix.wav']
    if intro_path is not None:
        start = intro['start_frame'] / 30
        end = (intro['start_frame'] + intro['duration_frames']) / 30
        window = f"enable='gte(t,{start:.9f})*lt(t,{end:.9f})'"
        background = intro.get('background', 'source')
        if background == 'blur':
            backdrop = f'[0:v]gblur=sigma=24:{window},eq=brightness=-0.10:{window}[backdrop];'
        elif background == 'dark':
            backdrop = f'[0:v]drawbox=c=0x09120d:t=fill:{window}[backdrop];'
        else:
            backdrop = '[0:v]null[backdrop];'
        graph = (f'[2:v]setpts=PTS-STARTPTS+{start:.9f}/TB[intro];'
                 f'{backdrop}[backdrop][intro]overlay=eof_action=pass:repeatlast=0:{window},'
                 'ass=subtitles.ass[out]')
        args += ['-c:v','libvpx-vp9','-i',intro_path,'-filter_complex',graph,'-map','[out]']
    else:
        args += ['-map','0:v','-vf','ass=subtitles.ass']
    args += ['-map','1:a','-t',str(duration),'-c:v','libx264','-preset','medium','-crf','19','-threads','4',
             '-c:a','aac','-b:a','192k','-movflags','+faststart',target.name]
    run(args,cwd=out,log=out/'final-render.log')
    return audit(project)


def captions_avoid_windows(captions,windows):
    # Sub-microsecond arithmetic noise is not a rendered caption overlap.
    return all(max(c['start'],w['start'])>=min(c['end'],w['end'])-1e-6 for c in captions for w in windows)


def audit(project):
    """Recheck an existing film without re-encoding or assuming topic identity."""
    project=Path(project).resolve();out=project/'rendered';target=out/'one-minute-final.mp4'
    timeline=json.loads((out/'timeline.json').read_text(encoding='utf-8'));shots=timeline['shots'];assets=timeline['assets'];duration=timeline.get('duration_seconds',60)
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
    source_pages={a.get('page_url') or a.get('sha256') for a in assets.values() if a.get('sha256') in intervals}
    source_pages.update(s['reviewed_visual']['page_url'] for s in shots if s['kind']=='reviewed_still')
    checks={'full_decode':not dec.stderr.strip(),'planned_duration':abs(float(media['format']['duration'])-duration)<.08,
            '1080p':(v['width'],v['height'])==(1920,1080),'no_source_interval_reuse':True,
            'captions_in_bounds':all(0<=c['start']<c['end']<=duration for c in captions),
            'captions_do_not_overlap':all(a['end']<=b['start']+.001 for a,b in zip(captions,captions[1:])),
            'audio_level':mean>-30 and peak<-.1}
    if anchor:=timeline.get('source_breakdown_url'):
        checks['source_breakdown_anchor_and_supplement']=(
            any(a.get('page_url')==anchor and a.get('sha256') in intervals for a in assets.values())
            and len(source_pages)>=2 and len(intervals)>=2)
    else:
        checks['multiple_source_assets']=len(source_pages)>=3
    if 'intro_overlay' in timeline:
        intro_overlay_input(project, timeline['intro_overlay'], round(duration * 30))
        checks['intro_overlay_input_verified'] = True
    from .chapter_motion import title_audio_checks
    checks.update(title_audio_checks(project,timing,captions,shots))
    sound_report=out/'source-audio.json'
    if any(s.get('mode') in ('immersive','quote','silent_demo') for s in shots):
        sound=json.loads(sound_report.read_text(encoding='utf-8'))
        checks['original_audio_stems_verified']=all(digest(out/name)==sha for name,sha in sound['stems'].items())
        checks['narration_yields_to_original']=sound['narration_silent_in_original_windows'] and sound['music_silent_in_original_windows']
        checks['no_narration_subtitles_on_original']=captions_avoid_windows(captions,sound['windows'])
        from .audio_audit import audit_editorial_audio
        audio_audit=audit_editorial_audio(project,out,timeline,duration)
        write_json(out/'audio-audit.json',audio_audit)
        checks.update(audio_audit['checks'])
        from .encoded_audio_review import inspect_final_original_audio
        encoded_audio=inspect_final_original_audio(project)
        write_json(out/'encoded-audio-review.json',encoded_audio)
        checks['final_encoded_original_audio_verified']=encoded_audio['passed']
    report={'checks':checks,'passed':all(checks.values()),'output':str(target),'sha256':digest(target),'duration':float(media['format']['duration']),
            'planned_duration':duration,'original_audio_seconds':sum(s['duration'] for s in shots if s.get('mode') in ('immersive','quote')),'silent_demo_seconds':sum(s['duration'] for s in shots if s.get('mode')=='silent_demo'),'shots':len(shots),'video_seconds':sum(s['duration'] for s in shots if s['kind']=='video'),'card_seconds':sum(s['duration'] for s in shots if s['kind']=='card'),'document_seconds':sum(s['duration'] for s in shots if s['kind']=='document'),
            'chapter_title_seconds':sum(s['duration'] for s in shots if s['kind']=='chapter_title'),
            'unique_source_files':len(set(intervals)|{s['reviewed_visual']['sha256'] for s in shots if s['kind']=='reviewed_still'}),
            'unique_referenced_source_identities':len(source_pages),
            **({'source_breakdown_url':anchor} if anchor else {}),
            'reviewed_still_seconds':sum(s['duration'] for s in shots if s['kind']=='reviewed_still'),
            'repeat_seconds':0,'voice':timing['voice'],'tempo_ratio':timing['tempo_ratio'],
            'still_motion':'fixed-size supersampled screenshot planes: continuous 3 percent push-in across contiguous same-source cuts; chrome fixed; cards push in','community_screenshot_shots':sum(bool(s.get('community_capture')) for s in shots),
            'audio_mean_db':mean,'audio_peak_db':peak,'subjective_listening_verified':False,'publication_authorized':False,'published':False,
            'limits':['Active agent researches, writes and visually annotates; no standalone arbitrary-topic reasoning service','Source interval reuse only; not semantic duplicate detection','TTS-provided word timing, not independent forced alignment','Assess independence by original author; file count is not independent evidence count','No direct listening interface; audio checks are technical only']}
    write_json(out/'qa.json',report)
    if not report['passed']:raise ValueError('Final QA failed; see qa.json')
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('project');p.add_argument('--acquire',action='store_true');p.add_argument('--voice',action='store_true');p.add_argument('--free-online',action='store_true');a=p.parse_args()
    print(json.dumps(render(a.project,synthesize=a.voice,acquire=a.acquire,free_online=a.free_online),ensure_ascii=True,indent=2))
