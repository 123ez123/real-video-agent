"""Original typographic news audition, reference-informed but no reference assets."""
from functools import lru_cache
from PIL import Image,ImageDraw,ImageFont,ImageOps
from .font_resolver import resolve_font
W,H,S=1280,720,2
BG=(247,246,242);INK=(23,25,29);BLUE=(42,81,220)
# Confirmed owner baseline; explicit legacy/classic remain available for replay.
DEFAULT_PALETTE = "electric_lime"
DEFAULT_MOTION = "lively"
PALETTES = {
    "electric_lime": {"background":(19,21,23),"ink":(241,242,237),"accent":(209,254,23),"meta":(163,167,166),"note":(163,167,166),"subtitle":(185,190,185),"footer":(163,167,166)},
    "legacy": {"background":BG,"ink":INK,"accent":BLUE,"meta":(119,120,124),"note":(116,118,124),"subtitle":(108,110,116),"footer":(137,138,142)},
    "cobalt": {"background":(247,249,252),"ink":(29,34,43),"accent":(42,76,164),"meta":(99,109,124),"note":(99,109,124),"subtitle":(87,98,113),"footer":(104,114,128)},
    "ice": {"background":(23,27,33),"ink":(242,245,248),"accent":(164,198,220),"meta":(162,174,186),"note":(162,174,186),"subtitle":(184,195,205),"footer":(162,174,186)},
    "olive": {"background":(247,244,235),"ink":(49,44,37),"accent":(103,112,76),"meta":(112,105,94),"note":(112,105,94),"subtitle":(102,96,84),"footer":(118,111,100)},
}


def palette_colors(name):
    if name not in PALETTES:
        raise ValueError("Unknown palette")
    return dict(PALETTES[name])


def ease(x):
    x=max(0.,min(1.,x));return 1-(1-x)**3


def smooth(x):
    x=max(0.,min(1.,x));return x*x*(3-2*x)


@lru_cache(maxsize=40)
def font(size,bold=False):return ImageFont.truetype(resolve_font(bold),round(size*S))


def spring_settle(x):
    """A single restrained overshoot, clamped to an exact readable landing."""
    x=max(0.,min(1.,x))
    c=1.1
    return 1+(c+1)*(x-1)**3+c*(x-1)**2


def frame(t,source=None,palette=DEFAULT_PALETTE,motion=DEFAULT_MOTION):
    if motion not in ("classic", "lively"):
        raise ValueError("Unknown motion")
    colors=palette_colors(palette)
    BG,INK,BLUE=(colors[k] for k in ("background","ink","accent"))
    im=Image.new('RGBA',(W*S,H*S),(*BG,255))
    def text(value,x,y,size=24,color=INK,alpha=1,bold=False,center=False,angle=0,clip=None):
        if alpha<=0:return
        layer=Image.new('RGBA',im.size);d=ImageDraw.Draw(layer);f=font(size,bold)
        box=d.textbbox((0,0),value,font=f)
        if center:x-=d.textlength(value,font=f)/(2*S)
        d.text((round(x*S),round(y*S)-box[1]),value,font=f,fill=(*color,round(255*min(1,alpha))))
        if angle:
            layer=layer.rotate(angle,Image.Resampling.BICUBIC,center=(round(x*S),round(y*S)))
        if clip is not None:
            import PIL.ImageChops
            mask=Image.new('L',im.size)
            ImageDraw.Draw(mask).rectangle(tuple(round(v*S) for v in clip),fill=255)
            layer.putalpha(PIL.ImageChops.multiply(layer.getchannel('A'),mask))
        im.alpha_composite(layer)
    def rect(box,fill,radius=0,alpha=1):
        layer=Image.new('RGBA',im.size);d=ImageDraw.Draw(layer)
        d.rounded_rectangle(tuple(round(x*S) for x in box),radius=round(radius*S),fill=(*fill,round(255*alpha)));im.alpha_composite(layer)
    text('EZ / 科技与 AI',52,34,22,bold=True)
    text('动效样式预览 · 待确认',992,37,15,colors["meta"])
    if t<3:
        # Three distinct information classes become one intentional editorial focus.
        labels=['新模型','新工具','新变化']
        for i,label in enumerate(labels):
            enter=ease((t-i*.13)/.65);select=smooth((t-1.35)/.9)
            y=176+i*116
            if i!=1:y+=(-1 if i==0 else 1)*select*76
            alpha=enter*(1-select if i!=1 else 1)*(1-smooth((t-2.2)/.65))
            x=640-95*(1-enter)
            size=88 if i!=1 else 96
            angle=0
            if motion == "lively":
                progress=(t-i*.16)/.78
                arrival=spring_settle(progress)
                x=640+(-1 if i%2==0 else 1)*210*(1-arrival)
                y+=32*(1-arrival)
                size*=.88+.12*arrival
                angle=(5 if i%2==0 else -5)*(1-smooth(progress))
                if i==1:
                    # A single emphasis pulse, not perpetual unreadable wobble.
                    import math
                    pulse=max(0.,min(1.,(t-1.35)/.7))
                    size*=1+.065*math.sin(math.pi*pulse)
            text(label,x,y,size,BLUE if i==1 else INK,alpha,True,True,angle)
            if motion == "lively" and i==1 and 1.3<t<2.75:
                capture=spring_settle((t-1.3)/.55)
                fade=smooth((t-1.3)/.15)*(1-smooth((t-2.2)/.55))
                gap=200+80*(1-capture)
                # Brackets actively frame the selected subject, not decoration.
                for side in (-1,1):
                    bx=640+side*gap
                    rect((bx-3,280,bx+3,384),BLUE,3,fade)
                    lo,hi=(bx,bx+20) if side<0 else (bx-20,bx)
                    rect((lo,280,hi,286),BLUE,2,fade)
                    rect((lo,378,hi,384),BLUE,2,fade)
            if i==1 and t>1.35:text('这一条，值得展开。',640,433,22,colors["note"],smooth((t-1.7)/.35)*(1-smooth((t-2.15)/.6)),center=True)
    title_in=ease((t-2.85)/.65);title_out=smooth((t-4.65)/.75)
    if 2.85<=t<5.4:
        if motion == "lively":
            # Four glyphs land in sequence, then hold completely still to read.
            for i,char in enumerate('只看重点'):
                q=(t-2.85-i*.07)/.62
                landing=spring_settle(q)
                text(char,460+i*120,270+110*(1-landing),116*(.9+.1*landing),
                     BLUE if i>=2 else INK,smooth(q)*(1-title_out),True,True,clip=(100,264,1180,397))
        else:
            # Glyph layer moves through a fixed reading mask, not a flashing selection box.
            layer=Image.new('RGBA',im.size);d=ImageDraw.Draw(layer);f=font(116,True);value='只看重点'
            width=d.textlength(value,font=f);box=d.textbbox((0,0),value,font=f)
            y=270+(1-title_in)*125
            d.text(((W*S-width)/2,y*S-box[1]),value,font=f,fill=(*INK,round(255*(1-title_out))))
            mask=Image.new('L',im.size);ImageDraw.Draw(mask).rectangle((100*S,264*S,1180*S,397*S),fill=255)
            import PIL.ImageChops
            layer.putalpha(PIL.ImageChops.multiply(layer.getchannel('A'),mask));im.alpha_composite(layer)
        text('少一点干扰。多一点看懂。',640,419,25,colors["subtitle"],title_in*(1-title_out),center=True)
    # The same compact blue editorial marker becomes the evidence window.
    marker=smooth((t-2.9)/.4)
    grow=ease((t-4.8)/1.2)
    if t>=2.9:
        x=600+(120-600)*grow;y=482+(87-482)*grow
        w=80+(1040-80)*grow;h=8+(585-8)*grow
        closing=1-smooth((t-17)/.8)
        rect((x,y,x+w,y+h),BLUE,4+4*grow,marker*closing)
        if source is not None and t>=4.85:
            source_alpha=smooth((t-4.85)/.3)*closing
            pic=ImageOps.contain(source,(round(w*S),round(h*S)),Image.Resampling.LANCZOS).convert('RGBA');pic.putalpha(round(255*source_alpha))
            px,py=round(x*S+(w*S-pic.width)/2),round(y*S+(h*S-pic.height)/2)
            if palette == "electric_lime":
                # A neutral source matte prevents brand green bleeding through
                # semi-transparent UI at entry/exit; original UI stays untinted.
                ImageDraw.Draw(im).rectangle((px,py,px+pic.width-1,py+pic.height-1),fill=(*BG,255))
            im.alpha_composite(pic,(px,py))
            text('ChatGPT Wallet · OpenAI 官方演示',346,36,20,INK,source_alpha)
    text('原创字形动效 / 官方资料片段 · 静音预览，不是独立产品实测',52,690,15,colors["footer"])
    return im.convert('RGB').resize((W,H),Image.Resampling.LANCZOS)


def render(source, expected, out_parent, palette=DEFAULT_PALETTE, motion=DEFAULT_MOTION):
    if motion not in ("classic", "lively"):
        raise ValueError("Unknown motion")
    colors = palette_colors(palette)
    import json, subprocess, uuid
    from pathlib import Path
    from .briefing_preview import sha
    from .briefing_motion_style import audit_video
    source = Path(source).resolve()
    if sha(source) != expected:
        raise ValueError("Source changed")
    out = Path(out_parent).resolve() / ("type-" + palette + "-" + uuid.uuid4().hex)
    out.mkdir(parents=True)
    target = out / "type-style-preview.mp4"
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", "30", "-i", str(source), "-t", "11", "-vf", "fps=25,scale=1040:585", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", "1280x720", "-framerate", "25", "-i", "pipe:0", "-an", "-frames:v", "450", "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(target)], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    def read_frame():
        raw = dec.stdout.read(1040*585*3)
        if len(raw) != 1040*585*3:
            raise ValueError("Short source; no frozen padding")
        return Image.frombytes("RGB", (1040,585), raw)
    try:
        source_frame = read_frame()
        for n in range(450):
            if 150 < n < 425:
                source_frame = read_frame()
            enc.stdin.write(frame(n/25, source_frame if n >= 122 else None, palette, motion).tobytes())
        enc.stdin.close()
        error = enc.stderr.read()
        if enc.wait(): raise RuntimeError(error.decode(errors="replace"))
        if dec.wait(): raise RuntimeError(dec.stderr.read().decode(errors="replace"))
    finally:
        for proc in (dec, enc):
            if proc.poll() is None: proc.kill(); proc.wait()
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(target), "-f", "null", "-"], check=True, capture_output=True)
    if sha(source) != expected: raise ValueError("Source changed during render")
    report = audit_video(target)
    report.update(palette=palette, palette_rgb=colors, animation_timing="type-v2-phone-unchanged", motion_variant=motion, source_color_grading=False, renderer="Pillow/FFmpeg 2x supersampled original typography", seconds=18, output_sha256=sha(target), source_sha256=expected,
        source_start=30, source_seconds=11, source_playback_start=6, first_source_frame_transition_hold_seconds=1.15, closing_result_hold_seconds=1,
        reference_source="https://center.design/project/apple-2/", reference_assets_in_output=False,
        original_motion_intent="Restrained stagger and single emphasis spring when lively is selected; information classes arrive, non-selected classes leave, focus is revealed through a glyph mask, editorial marker becomes an intact evidence window.",
        storyboard_times=[.9,2.1,2.85,3.9,4.85,5.15,6.3,17,17.9], independent_visual_review="pending", review_scope="Renderer does not perform visual inspection; current encoded clip awaits independent review.",
        style_approved=False, baseline_reference="lime-lively-v4" if (palette,motion)==("electric_lime","lively") else None, baseline_user_confirmed=(palette,motion)==("electric_lime","lively"), default_style_changed=True, no_audio=True, tts_called=False, full_decode=True, formal_film_complete=False, published=False, scheduled=False,
        source_url="https://openai.com/index/introducing-chatgpt-wallet/", rights_note="Private source commentary/style evaluation; not public redistribution clearance", remotion_verified=False)
    (out/"style-qa.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    return {"output":str(target), **report}


if __name__ == "__main__":
    import json, sys
    print(json.dumps(render(*sys.argv[1:]), ensure_ascii=False))


