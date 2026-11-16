"""Original explanatory flow animation; not product footage or a test result."""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
import subprocess
from PIL import Image, ImageDraw, ImageFont
from .font_resolver import resolve_font

WIDTH,HEIGHT=1200,454
ALLOWED={'mechanism','labels','step_seconds','rework','status_labels','title'}


def validate(spec):
    if not isinstance(spec,dict) or set(spec)-ALLOWED:raise ValueError('Unsupported animation parameter')
    if spec.get('mechanism') not in ('flow_check','sequence','kinetic_summary'):raise ValueError('Unsupported mechanism')
    labels=spec.get('labels',['请求','工具执行','结果检查'])
    if not isinstance(labels,list) or len(labels)!=3 or any(not isinstance(s,str) or not 1<=len(s)<=10 or '\n' in s for s in labels):raise ValueError('Three short labels required')
    step=spec.get('step_seconds',2)
    if type(step) not in (float,int) or not math.isfinite(step) or not 1<=step<=4:raise ValueError('Invalid step duration')
    if type(spec.get('rework',True))!=bool:raise ValueError('Rework must be boolean')
    statuses=spec.get('status_labels',{})
    if (not isinstance(statuses,dict) or set(statuses)-{'process','check','retry','return'}
            or any(not isinstance(v,str) or not 1<=len(v)<=20 or '\n' in v for v in statuses.values())):
        raise ValueError('Invalid status labels')
    if spec['mechanism']=='kinetic_summary':
        title=spec.get('title')
        if not isinstance(title,str) or not 1<=len(title)<=14 or '\n' in title:
            raise ValueError('Kinetic summary needs a title of 1–14 characters')
        if set(spec)-{'mechanism','labels','title'}:
            raise ValueError('Kinetic summary accepts only labels and title')
    elif 'title' in spec:raise ValueError('Title is only for kinetic summary')
    return labels,float(step),spec.get('rework',True)


def state(spec,seconds):
    _,step,rework=validate(spec)
    if not math.isfinite(seconds) or seconds<0:raise ValueError('Invalid animation clock')
    if spec['mechanism']=='kinetic_summary':
        phase=0 if seconds<1.35 else 1 if seconds<2.6 else 2
        return {'phase':phase,'progress':min(1.,seconds/3.9),'path':(0,0,'typography'),'done':seconds>=3.9,'rework':False}
    # One continuous explanatory cycle, then retain the completed result.
    paths=[(0,1,'transfer'),(1,1,'process'),(1,2,'transfer')]
    if rework:paths += [(2,2,'check'),(2,1,'retry'),(1,1,'process'),(1,2,'transfer')]
    paths += [(2,2,'check'),(2,0,'return')]
    if spec['mechanism']=='sequence':
        paths=[(0,0,'process'),(0,1,'transfer'),(1,1,'process'),(1,2,'transfer'),(2,2,'check')]
    phase=min(int(seconds/step),len(paths)-1)
    progress=min(1.,max(0.,(seconds-phase*step)/step))
    return {'phase':phase,'progress':progress,'path':paths[phase],'done':seconds>=len(paths)*step,'rework':rework}


def frame(spec,seconds,*,absolute_start=0,program_duration=60):
    labels,_,_=validate(spec);s=state(spec,seconds)
    from .briefing_continuous_motion import background
    im=background(absolute_start+seconds,program_duration,(WIDTH,HEIGHT),track=False);d=ImageDraw.Draw(im)
    if spec['mechanism']=='kinetic_summary':return kinetic_frame(spec,seconds,im)
    regular=ImageFont.truetype(resolve_font(),25);small=ImageFont.truetype(resolve_font(),20)
    centers=[(150,210),(600,210),(1050,210)]
    # Fixed labels; changing paths, progress arcs, document and validation marks carry meaning.
    d.text((30,18),'原创机制示意 · 非产品界面 / 非实测结果',font=small,fill='#a2acb6')
    for a,b in [(0,1),(1,2)]:
        x,y=centers[a];xx,yy=centers[b]
        d.line((x+60,y,xx-60,yy),fill='#53616f',width=5)
        d.polygon([(xx-60,yy),(xx-77,yy-10),(xx-77,yy+10)],fill='#53616f')
    for i,(x,y) in enumerate(centers):
        d.ellipse((x-55,y-55,x+55,y+55),fill='#202a33',outline='#53616f',width=3)
        d.text((x-d.textlength(labels[i],font=regular)/2,y+78),labels[i],font=regular,fill='#e8ede7')
        if i==0:
            d.rectangle((x-19,y-27,x+19,y+27),outline='#e8ede7',width=3)
            for dy in [-12,0,12]:d.line((x-10,y+dy,x+11,y+dy),fill='#e8ede7',width=2)
        elif i==1:
            for dx,dy in [(-17,-17),(5,-17),(-17,5),(5,5)]:d.rectangle((x+dx,y+dy,x+dx+13,y+dy+13),outline='#e8ede7',width=2)
        else:
            # Neutral inspection/question marker, never a completed-success tick.
            # This diagram proposes checks; it does not certify the real product.
            question_font=ImageFont.truetype(resolve_font(bold=True),54)
            box=d.textbbox((0,0),'?',font=question_font)
            d.text((x-d.textlength('?',font=question_font)/2,y-(box[3]-box[1])/2-box[1]),'?',font=question_font,fill='#e8ede7')
    a,b,kind=s['path'];u=s['progress'];x,y=centers[a];xx,yy=centers[b]
    if kind in ('process','check'):
        d.arc((x-64,y-64,x+64,y+64),-90,-90+360*u,fill='#d1fe17',width=8)
        # Small cells fill as work is performed; not a benchmark or measured performance.
        for j in range(int(u*5)):
            d.rectangle((x-46+j*20,y-104,x-33+j*20,y-90),fill='#d1fe17')
    else:
        if kind=='retry':
            py=110;points=[(x,y-58),(x,py),(xx,py),(xx,yy-58)];d.line(points,fill='#f1b65a',width=4)
            px=x+(xx-x)*u;ty=py;color='#f1b65a'
        elif kind=='return':
            py=355;points=[(x,y+58),(x,py),(xx,py),(xx,yy+58)];d.line(points,fill='#d1fe17',width=4)
            px=x+(xx-x)*u;ty=py;color='#d1fe17'
        else:px=x+(xx-x)*u;ty=y;color='#d1fe17'
        d.rounded_rectangle((px-13,ty-10,px+13,ty+10),radius=4,fill=color)
    defaults=({'process':'当前步骤进行中','check':'核对当前步骤','retry':'返回前一步','return':'完成后返回'} if spec['mechanism']=='sequence' else {'process':'工具处理请求','check':'对照任务要求检查','retry':'未通过 → 返回工具重试','return':'检查后返回结果'})
    statuses=dict(defaults,**spec.get('status_labels',{}))
    if kind=='retry':d.text((445,68),statuses['retry'],font=small,fill='#f1b65a')
    elif kind=='return':d.text((440,385),statuses['return'],font=small,fill='#d1fe17')
    elif kind=='check':d.text((min(890,WIDTH-30-d.textlength(statuses['check'],font=small)),68),statuses['check'],font=small,fill='#d1fe17')
    elif kind=='process':d.text((480,68),statuses['process'],font=small,fill='#d1fe17')
    if s['done']:d.text((30,400),'流程示意完成；不代表任何具体产品必然成功',font=small,fill='#a2acb6')
    return im


def kinetic_frame(spec,seconds,background):
    """Information classes focus into one headline; no fabricated product UI.

    Original stagger/spring/bracket language from the confirmed type-style code,
    with episode-supplied labels/title rather than the fixed audition wording.
    """
    from .briefing_type_style import smooth,spring_settle
    from PIL import ImageChops
    im=background.convert('RGBA')
    ink=(241,242,237);lime=(209,254,23)
    def text(value,x,y,size,alpha=1,color=ink):
        if alpha<=0:return
        layer=Image.new('RGBA',im.size);d=ImageDraw.Draw(layer)
        font=ImageFont.truetype(resolve_font(bold=True),round(size))
        box=d.textbbox((0,0),value,font=font)
        width=d.textlength(value,font=font)
        d.text((round(x-width/2),round(y)-box[1]),value,font=font,fill=(*color,round(255*min(1.,alpha))))
        # Deliberate fixed mask lets incoming title glyphs settle without colliding
        # with the bottom provenance line.
        mask=Image.new('L',im.size);ImageDraw.Draw(mask).rectangle((20,54,1180,378),fill=255)
        layer.putalpha(ImageChops.multiply(layer.getchannel('A'),mask));im.alpha_composite(layer)
    d=ImageDraw.Draw(im)
    d.text((30,18),'原创信息归纳 · 非产品界面 / 非实测结果',font=ImageFont.truetype(resolve_font(),20),fill='#a2acb6')
    if seconds<2.6:
        selection=smooth((seconds-1.35)/.72)
        exit=smooth((seconds-2.12)/.46)
        for i,label in enumerate(spec['labels']):
            q=(seconds-.14*i)/.72;arrival=spring_settle(q)
            x=600+(-1 if i%2==0 else 1)*180*(1-arrival)
            y=82+i*96+20*(1-arrival)
            if i!=1:y+=(-1 if i==0 else 1)*selection*48
            alpha=smooth(q)*(1-exit)*(1-selection if i!=1 else 1)
            size=(55 if i==1 else 47)*(.9+.1*arrival)
            if i==1:size*=1+.045*math.sin(math.pi*selection)
            text(label,x,y,size,alpha,lime if i==1 else ink)
        capture=spring_settle((seconds-1.3)/.55)
        alpha=smooth((seconds-1.3)/.18)*(1-exit)
        layer=Image.new('RGBA',im.size);dd=ImageDraw.Draw(layer)
        focusfont=ImageFont.truetype(resolve_font(bold=True),55)
        half=dd.textlength(spec['labels'][1],font=focusfont)/2+28+60*(1-capture)
        for side in (-1,1):
            x=600+side*half
            dd.line((x,170,x,238),fill=(*lime,round(alpha*255)),width=3)
            dd.line((x,170,x-side*16,170),fill=(*lime,round(alpha*255)),width=3)
            dd.line((x,238,x-side*16,238),fill=(*lime,round(alpha*255)),width=3)
        im.alpha_composite(layer)
    if seconds>=2.6:
        title=spec['title'];size=min(78,960/max(len(title),1));spacing=size*1.06
        start=600-(len(title)-1)*spacing/2
        for i,char in enumerate(title):
            q=(seconds-2.6-i*.045)/.62;landing=spring_settle(q)
            text(char,start+i*spacing,175+70*(1-landing),size*(.94+.06*landing),smooth(q),lime)
        reveal=smooth((seconds-3.25)/.55)
        # The compact editorial marker ties the three claims into a conclusion.
        dd=ImageDraw.Draw(im);width=180*reveal
        dd.rounded_rectangle((600-width/2,288,600+width/2,294),radius=3,fill=(*lime,round(255*reveal)))
    return im.convert('RGB')


def render(spec,target,duration=10,fps=25,*,absolute_start=0,program_duration=60):
    validate(spec)
    if type(duration) not in (int,float) or not math.isfinite(duration) or not 0<duration<=60:raise ValueError('Invalid duration')
    if type(fps)!=int or not 1<=fps<=60:raise ValueError('Invalid fps')
    target=Path(target)
    if target.exists() or target.is_symlink():raise ValueError('Refuse existing animation output')
    target.parent.mkdir(parents=True,exist_ok=True)
    proc=subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pixel_format','rgb24','-video_size',f'{WIDTH}x{HEIGHT}','-framerate',str(fps),'-i','pipe:0','-an','-frames:v',str(math.ceil(duration*fps)),'-c:v','libx264','-threads','2','-preset','veryfast','-crf','22','-pix_fmt','yuv420p','-movflags','+faststart',str(target)],stdin=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        for n in range(math.ceil(duration*fps)):proc.stdin.write(frame(spec,n/fps,absolute_start=absolute_start,program_duration=program_duration).tobytes())
        proc.stdin.close();error=proc.stderr.read();code=proc.wait()
        if code:raise RuntimeError(error.decode(errors='replace'))
    except BaseException:
        proc.kill();proc.wait();raise
    subprocess.run(['ffmpeg','-v','error','-i',str(target),'-f','null','-'],check=True,capture_output=True)
    return {'kind':'motion_graphic','mechanism':spec['mechanism'],'duration':duration,'fps':fps,'is_product_footage':False,'is_independent_test':False,'visual_review':'pending'}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('output');args=parser.parse_args()
    print(json.dumps(render({'mechanism':'flow_check','step_seconds':1,'rework':True},args.output),ensure_ascii=False))
