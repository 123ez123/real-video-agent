"""Readable, non-subtitle motion behind intact source footage.

The absolute program clock prevents a light/progress restart at every sentence.
This is a presentation layer, not evidence of product activity or editorial QA.
"""
from __future__ import annotations
import math
from pathlib import Path
import subprocess
import numpy as np
from PIL import Image, ImageDraw

BASE = (19, 21, 23)
LIME = (209, 254, 23)


def bounds(seconds, program_duration, size):
    if (type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds < 0
            or type(program_duration) not in (int, float) or not math.isfinite(program_duration)
            or not 0 < program_duration <= 14400 or seconds > program_duration + .1):
        raise ValueError('Finite absolute program clock required')
    if (not isinstance(size, tuple) or len(size) != 2
            or any(type(v) is not int or not 64 <= v <= 4096 for v in size)):
        raise ValueError('Valid frame dimensions required')


def background(seconds, program_duration, size=(1280, 720), *, track=True):
    """Subtle drifting light and a one-way playback track; never cycles a result."""
    bounds(seconds, program_duration, size)
    w, h = size
    # Low resolution continuous field is bilinearly enlarged. No random flicker,
    # wrap jump, hard flash or frame-index reset; the source UI is never transformed.
    sw, sh = max(64, w // 5), max(64, h // 5)
    y, x = np.mgrid[0:sh, 0:sw].astype(np.float32)
    x /= sw; y /= sh
    cx = .5 + .38 * math.sin(seconds * .43 + .4)
    cy = .48 + .32 * math.cos(seconds * .37 + .8)
    field = np.exp(-((x-cx)**2/.10 + (y-cy)**2/.20))
    band = .5 + .5 * np.sin(x*5.8 + y*2.2 - seconds*.65)
    light = field*28 + band*7
    rgb = np.stack([BASE[i]+light*(.85,1.,.32)[i] for i in range(3)], axis=2)
    image = Image.fromarray(np.uint8(np.clip(rgb, 0, 255)), 'RGB').resize(size, Image.Resampling.BILINEAR)
    if not track:
        return image
    # This is explicitly program progress, not a product progress indicator.
    # At 16:9 it sits between source metadata and the evidence window.
    line_y = round(h*.102)
    scale = 3
    strip_height = 10
    track = Image.new('RGBA', (w*scale,strip_height*scale))
    draw = ImageDraw.Draw(track)
    left,right=round(w*.032)*scale,round(w*.968)*scale
    yy=(strip_height//2)*scale
    draw.line((left,yy,right,yy),fill=(80,88,73,120),width=scale)
    q=min(1.,seconds/program_duration)
    end=left+(right-left)*q
    draw.line((left,yy,end,yy),fill=(*LIME,190),width=2*scale)
    # A constant-speed sheen makes a reading hold visually alive without shaking
    # any evidence or causing a repetitive pipeline animation.
    radius=3*scale
    draw.ellipse((end-radius,yy-radius,end+radius,yy+radius),fill=(*LIME,255))
    result=image.convert('RGBA')
    # Visible editorial light rails sit OUTSIDE the evidence crop. Their smooth
    # travel is independent of long episode progress, so a 10-minute programme
    # still has readable motion during a source hold. They never modify the UI.
    rail=Image.new('RGBA',size)
    rd=ImageDraw.Draw(rail)
    for side,phase in ((.017,0),(.983,2.2)):
        cy=h*(.47+.23*math.sin(seconds*.8+phase))
        half=h*.16
        for offset in range(-round(half),round(half)+1):
            yy=round(cy+offset)
            alpha=round(230*max(0,1-abs(offset)/half)**1.3)
            xx=round(w*side)
            rd.line((xx-6,yy,xx+6,yy),fill=(*LIME,alpha//4))
            rd.line((xx-1,yy,xx+2,yy),fill=(*LIME,alpha))
    result=Image.alpha_composite(result,rail)
    result.alpha_composite(track.resize((w,strip_height),Image.Resampling.LANCZOS),(0,line_y-strip_height//2))
    return result.convert('RGB')


def decorate_board(board, seconds, program_duration, *, background_colors=((17,22,28),BASE)):
    """Replace only exact blank background pixels; preserve every authored pixel.

    Feed the blank evidence board, then overlay source footage AFTER this layer.
    Never feed source screenshots/UI directly: their background must stay genuine.
    """
    board=board.convert('RGB')
    result=np.array(background(seconds,program_duration,board.size))
    original=np.array(board)
    mask=np.zeros(original.shape[:2],dtype=bool)
    for color in background_colors:
        mask |= np.all(original==color,axis=2)
    result[~mask]=original[~mask]
    return Image.fromarray(result,'RGB')


def render_board(board_path, target, duration, absolute_start, program_duration, fps=25):
    if (type(duration) not in (int,float) or not math.isfinite(duration) or duration<=0
            or type(fps) is not int or not 1<=fps<=60):
        raise ValueError('Valid duration and integer fps required')
    count=math.ceil(duration*fps)
    bounds(absolute_start+(count-1)/fps,program_duration,(1280,720))
    target=Path(target)
    if target.exists() or target.is_symlink():raise ValueError('Refuse existing output')
    target.parent.mkdir(parents=True,exist_ok=True)
    with Image.open(board_path) as source:board=source.convert('RGB')
    bounds(absolute_start,program_duration,board.size)
    proc=subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pixel_format','rgb24',
        '-video_size',f'{board.width}x{board.height}','-framerate',str(fps),'-i','pipe:0',
        '-an','-frames:v',str(count),'-c:v','libx264','-threads','2','-preset','veryfast',
        '-crf','20','-pix_fmt','yuv420p','-movflags','+faststart',str(target)],
        stdin=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        for n in range(count):
            proc.stdin.write(decorate_board(board,absolute_start+n/fps,program_duration).tobytes())
        proc.stdin.close();error=proc.stderr.read();code=proc.wait()
        if code:raise RuntimeError(error.decode(errors='replace'))
    except BaseException:
        proc.kill();proc.wait();raise
    subprocess.run(['ffmpeg','-v','error','-i',str(target),'-f','null','-'],check=True,capture_output=True)
    return {'schema':'continuous-background/v1','absolute_start':absolute_start,
        'program_duration':program_duration,'duration':duration,'frames':count,'fps':fps,
        'motion_layers':['continuous background light','outside-evidence travelling light rails','one-way program progress track'],
        'source_protection':'overlay unmodified evidence after the background',
        'visual_quality_review':'pending','is_product_activity':False}
