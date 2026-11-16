"""Explicitly authorized Pillow/FFmpeg fallback, never claimed as Remotion output."""
import json,math,subprocess,uuid
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont,ImageFilter
from .font_resolver import resolve_font
from .briefing_preview import sha
from .briefing_motion_style import audit_video
W,H,FPS=1280,720,25
FONTS={s:ImageFont.truetype(resolve_font(s>=40),s) for s in (16,17,21,24,28,68)}

def ease(x):
    x=max(0.,min(1.,x));return x*x*(3-2*x)

def frame(t,source=None):
    yy,xx=np.mgrid[0:180,0:320]
    cx=213+24*math.sin(t/8);cy=72+13*math.cos(t/10)
    glow=np.exp(-((xx-cx)**2/7000+(yy-cy)**2/4300))
    beam=np.exp(-((yy-(135-xx*.33+t*1.5))**2/180))*np.exp(-((xx-(80+t*8))**2/10000))
    rgb=np.stack((7+glow*12+beam*18,15+glow*30+beam*36,25+glow*39+beam*40),axis=-1).clip(0,255).astype(np.uint8)
    im=Image.fromarray(rgb).resize((W,H),Image.Resampling.BICUBIC);layer=Image.new('RGBA',(W,H));ld=ImageDraw.Draw(layer)
    # A tilted 3-D orbit stack with depth-dependent brightness and persistent camera drift.
    for k in range(3):
        pts=[];rad=280-k*48;angle=t*(.16+k*.035)+k*.8
        for j in range(181):
            a=j*2*math.pi/180;u=rad*math.cos(a);v=rad*math.sin(a)
            x=u*math.cos(angle)-v*.3*math.sin(angle);y=u*math.sin(angle)*.45+v*.3*math.cos(angle)
            pts.append((930+x+16*math.sin(t/7),345+y+k*24))
        ld.line(pts,fill=[(113,196,215,150),(188,228,130,140),(79,149,176,130)][k],width=3+k)
        p=pts[int((t*.06+k*.23)%1*180)]
        ld.ellipse((p[0]-5,p[1]-5,p[0]+5,p[1]+5),fill=(211,249,174,230))
    bloom=layer.filter(ImageFilter.GaussianBlur(13));im=Image.alpha_composite(im.convert('RGBA'),bloom);im=Image.alpha_composite(im,layer)
    d=ImageDraw.Draw(im)
    for j in range(14):
        x=-600+j*150+t*16;d.line((640+(x-640)*.14,220,x,760),fill=(61,106,128,100),width=1)
    for j in range(7):
        y=260+j*j*12+t*2;d.line((0,y,1280,y),fill=(50,87,107,80),width=1)
    for i in range(40):
        x=((i*197)%1530)-150+t*(6+(i%4)*4);y=((i*113)%680)+15-t*(i%3)
        r=1+(i%3==0);d.ellipse((x-r,y-r,x+r,y+r),fill=(121,174,177,150))
    def text(x,y,s,size=24,color=(235,245,238,255)):
        overlay=Image.new('RGBA',(W,H));ImageDraw.Draw(overlay).text((x,y),s,font=FONTS[size],fill=color);im.alpha_composite(overlay)
    text(48,24,'EZ / 科技新闻',24,(209,254,87,255));text(952,28,'动效样式预览 · 待确认',17,(169,191,199,255))
    if t<4.5:
        a=ease(t/1.1)*(1-ease((t-3.35)/1.15));y=214+60*(1-ease(t/1.1))
        text(95,y,'把变化，看清楚',68,(239,246,233,round(255*a)))
        text(100,y+110,'真实资料，让下一步更清楚。',28,(181,208,211,round(255*a)))
        line=Image.new('RGBA',(W,H));ImageDraw.Draw(line).line((100,y+177,100+720*ease(t/4.1),y+177),fill=(209,254,87,round(220*a*(1-ease((t-3.3)/.7)))),width=3);im.alpha_composite(line)
    if source is not None:
        u=ease((t-4)/1);width=round(530+510*u);height=round(width*9/16)
        x=round((W-width)/2+(1-u)*100);y=round(87+(1-u)*42)
        # Stable reading plane. After the full source segment, a one-second
        # deliberate result hold/fade closes the audition, never a decode fallback.
        alpha=ease((t-4)/.28)*(1-ease((t-15)/.8))
        pic=source.resize((width,height),Image.Resampling.LANCZOS).convert('RGBA')
        plane=Image.new('RGBA',(W,H));plane.alpha_composite(pic,(x,y));pd=ImageDraw.Draw(plane)
        pd.rounded_rectangle((x-3,y-3,x+width+2,y+height+2),radius=4,outline=(106,174,190,240),width=2)
        pd.line((x,y-7,x+int(width*min(1,(t-4)/11)),y-7),fill=(209,254,87,255),width=3)
        if alpha<1:plane.putalpha(plane.getchannel('A').point(lambda v:round(v*alpha)))
        im.alpha_composite(plane)
        text(345,29,'ChatGPT Wallet · OpenAI 官方演示',21,(235,245,238,round(255*alpha)))
    text(48,688,'原创动效包装 → 官方资料片段；静音样式预览，不是独立产品实测',16,(162,186,195,255))
    return im.convert('RGB')


def render(source,expected,out_parent):
    source=Path(source).resolve()
    if sha(source)!=expected:raise ValueError('Source changed')
    out=Path(out_parent).resolve()/('fallback-'+uuid.uuid4().hex);out.mkdir(parents=True);target=out/'motion-style-preview.mp4'
    dec=subprocess.Popen(['ffmpeg','-v','error','-ss','30','-i',str(source),'-t','11','-vf','fps=25,scale=960:540','-f','rawvideo','-pix_fmt','rgb24','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    enc=subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pixel_format','rgb24','-video_size','1280x720','-framerate','25','-i','pipe:0','-an','-frames:v','400','-c:v','libx264','-threads','2','-preset','veryfast','-crf','20','-pix_fmt','yuv420p','-movflags','+faststart',str(target)],stdin=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        source_frame=None
        for n in range(400):
            if 100<=n<375:
                raw=dec.stdout.read(960*540*3)
                if len(raw)!=960*540*3:raise ValueError('Short source; no frozen padding')
                source_frame=Image.frombytes('RGB',(960,540),raw)
            enc.stdin.write(frame(n/25,source_frame).tobytes())
        enc.stdin.close();error=enc.stderr.read()
        if enc.wait():raise RuntimeError(error.decode(errors='replace'))
        if dec.wait():raise RuntimeError(dec.stderr.read().decode(errors='replace'))
    finally:
        for proc in (dec,enc):
            if proc.poll() is None:proc.kill();proc.wait()
    subprocess.run(['ffmpeg','-v','error','-i',str(target),'-f','null','-'],check=True,capture_output=True)
    if sha(source)!=expected:raise ValueError('Source changed during render')
    report=audit_video(target);report.update(renderer='Pillow/FFmpeg explicitly authorized fallback',remotion_verified=False,
        remotion_blocker='uv_interface_addresses even after approved escalation',output_sha256=sha(target),source_sha256=expected,
        source_start=30,source_seconds=11,seconds=16,closing_result_hold_seconds=1,no_audio=True,tts_called=False,full_decode=True,
        scope='private-style-audition',style_approved=False,default_style_changed=False,formal_film_complete=False,published=False,scheduled=False,
        source_url='https://openai.com/index/introducing-chatgpt-wallet/',rights_note='Private source commentary and style evaluation only; not public distribution clearance')
    (out/'style-qa.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));return {'output':str(target),**report}

if __name__=='__main__':
    import sys
    print(json.dumps(render(*sys.argv[1:]),ensure_ascii=False))
