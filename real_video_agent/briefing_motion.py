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
ALLOWED={'mechanism','labels','step_seconds','rework','status_labels'}


def validate(spec):
    if not isinstance(spec,dict) or set(spec)-ALLOWED:raise ValueError('Unsupported animation parameter')
    if spec.get('mechanism') not in ('flow_check','sequence'):raise ValueError('Unsupported mechanism')
    labels=spec.get('labels',['请求','工具执行','结果检查'])
    if not isinstance(labels,list) or len(labels)!=3 or any(not isinstance(s,str) or not 1<=len(s)<=10 or '\n' in s for s in labels):raise ValueError('Three short labels required')
    step=spec.get('step_seconds',2)
    if type(step) not in (float,int) or not math.isfinite(step) or not 1<=step<=4:raise ValueError('Invalid step duration')
    if type(spec.get('rework',True))!=bool:raise ValueError('Rework must be boolean')
    statuses=spec.get('status_labels',{})
    if (not isinstance(statuses,dict) or set(statuses)-{'process','check','retry','return'}
            or any(not isinstance(v,str) or not 1<=len(v)<=20 or '\n' in v for v in statuses.values())):
        raise ValueError('Invalid status labels')
    return labels,float(step),spec.get('rework',True)


def state(spec,seconds):
    _,step,rework=validate(spec)
    if not math.isfinite(seconds) or seconds<0:raise ValueError('Invalid animation clock')
    # One continuous explanatory cycle, then retain the completed result.
    paths=[(0,1,'transfer'),(1,1,'process'),(1,2,'transfer')]
    if rework:paths += [(2,2,'check'),(2,1,'retry'),(1,1,'process'),(1,2,'transfer')]
    paths += [(2,2,'check'),(2,0,'return')]
    if spec['mechanism']=='sequence':
        paths=[(0,0,'process'),(0,1,'transfer'),(1,1,'process'),(1,2,'transfer'),(2,2,'check')]
    phase=min(int(seconds/step),len(paths)-1)
    progress=min(1.,max(0.,(seconds-phase*step)/step))
    return {'phase':phase,'progress':progress,'path':paths[phase],'done':seconds>=len(paths)*step,'rework':rework}


def frame(spec,seconds):
    labels,_,_=validate(spec);s=state(spec,seconds)
    im=Image.new('RGB',(WIDTH,HEIGHT),'#11161c');d=ImageDraw.Draw(im)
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
        else:d.line((x-23,y,x-7,y+17,x+25,y-20),fill='#e8ede7',width=5)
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


def render(spec,target,duration=10,fps=25):
    validate(spec)
    if type(duration) not in (int,float) or not math.isfinite(duration) or not 0<duration<=60:raise ValueError('Invalid duration')
    if type(fps)!=int or not 1<=fps<=60:raise ValueError('Invalid fps')
    target=Path(target)
    if target.exists() or target.is_symlink():raise ValueError('Refuse existing animation output')
    target.parent.mkdir(parents=True,exist_ok=True)
    proc=subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pixel_format','rgb24','-video_size',f'{WIDTH}x{HEIGHT}','-framerate',str(fps),'-i','pipe:0','-an','-frames:v',str(math.ceil(duration*fps)),'-c:v','libx264','-threads','2','-preset','veryfast','-crf','22','-pix_fmt','yuv420p','-movflags','+faststart',str(target)],stdin=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        for n in range(math.ceil(duration*fps)):proc.stdin.write(frame(spec,n/fps).tobytes())
        proc.stdin.close();error=proc.stderr.read();code=proc.wait()
        if code:raise RuntimeError(error.decode(errors='replace'))
    except BaseException:
        proc.kill();proc.wait();raise
    subprocess.run(['ffmpeg','-v','error','-i',str(target),'-f','null','-'],check=True,capture_output=True)
    return {'kind':'motion_graphic','mechanism':spec['mechanism'],'duration':duration,'fps':fps,'is_product_footage':False,'is_independent_test':False,'visual_review':'pending'}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('output');args=parser.parse_args()
    print(json.dumps(render({'mechanism':'flow_check','step_seconds':1,'rework':True},args.output),ensure_ascii=False))
