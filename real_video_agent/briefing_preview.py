"""Private storyboard preview of approved audio; never completes film gates.

Uses measured raw Fish timestamps with unchanged narration, not frame-shifted
production timestamps. Graphics are explicitly editorial diagrams, not evidence.
"""
from __future__ import annotations
import argparse, hashlib, json, math, subprocess, wave, uuid
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps
from .font_resolver import resolve_font


def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def read(p): return json.loads(Path(p).read_text())
def write(p,x): Path(p).write_text(json.dumps(x,ensure_ascii=False,indent=2))
def run(args): subprocess.run([str(a) for a in args],check=True,capture_output=True)
def ass_time(s):
    n=round(s*100);return f'{n//360000}:{n//6000%60:02}:{n//100%60:02}.{n%100:02}'
def escape(s): return s.replace('\\','\\\\').replace('{','\\{').replace('}','\\}').replace('\n','\\N')

def captions(timing,duration):
    """Group measured words; punctuation/gaps remain from source. No interpolation."""
    out=[]
    for clause in timing['clauses']:
        words=clause['words']; group=[]
        if not words:raise ValueError('Missing measured words')
        prior=0
        for word in words:
            a,z=word.get('char_start'),word.get('char_end')
            if not isinstance(a,int) or not isinstance(z,int) or not 0<=prior<=a<z<=len(clause['text']) or clause['text'][a:z]!=word.get('text'):
                raise ValueError('Invalid word character binding')
            prior=z
        last_time=-1.0
        for w in words:
            if w['raw_start']<last_time-.001:raise ValueError('Non-monotonic measured words')
            last_time=w['raw_end']
            if not 0<=w['raw_start']<w['raw_end']<=duration+.03: raise ValueError('Invalid raw word interval')
        # Sentence boundaries have priority over length. Never borrow time or words
        # from the next sentence merely to make a short caption look longer.
        sentences=[];sentence=[]
        for i,w in enumerate(words):
            sentence.append(w)
            next_start=words[i+1]['char_start'] if i+1<len(words) else len(clause['text'])
            boundary=clause['text'][w['char_end']:next_start]
            if any(c in '。；！？;!?\n' for c in boundary+w['text'][-1:]) or i+1==len(words):
                sentences.append(sentence);sentence=[]
        for sentence in sentences:
            groups=[];group=[]
            for w in sentence:
                if group and w['char_end']-group[0]['char_start']>22:
                    groups.append(group);group=[]
                group.append(w)
            if group:groups.append(group)
            if len(groups)>1:
                tail=groups[-1];prev=groups[-2]
                def tiny(items):
                    return sum(len(x['text']) for x in items)<=3 or items[-1]['raw_end']-items[0]['raw_start']<.45
                if tiny(tail):
                    if tail[-1]['char_end']-prev[0]['char_start']<=25:
                        groups[-2:]=[prev+tail]
                    else:
                        # Rebalance only at measured word boundaries, within this sentence.
                        while tiny(tail) and len(prev)>1 and tail[-1]['char_end']-prev[-1]['char_start']<=25:
                            tail.insert(0,prev.pop())
            for group in groups:
                text=clause['text'][group[0]['char_start']:group[-1]['char_end']]
                out.append({'start':group[0]['raw_start'],'end':min(duration,group[-1]['raw_end']),'text':text})
    for a,b in zip(out,out[1:]):
        if a['end']>b['start']+.001:raise ValueError('Overlapping subtitle groups')
    return out

def validate(project,plan):
    p=Path(project);t=read(p/'voice/timing.json');b=read(p/'brief.json');w=p/'voice/narration.wav'
    from .editorial_gates import require_audio_approval
    require_audio_approval(p)
    promotion=read(p/'research/promotion.json'); approval=read(p/'research/audio-review.json')
    if approval.get('reviewer')!='user' or approval.get('verdict')!='pass' or not approval.get('user_acceptance') or approval.get('sha256')!=promotion.get('audio_packet_sha256'):
        raise ValueError('Current user audio acceptance required')
    for rel in ('script.json','voice/timing.json','voice/narration.wav'):
        if promotion.get('audio_input_sha256',{}).get(rel)!=sha(p/rel):raise ValueError('Promoted audio input changed')
    if plan.get('scope')!='private-storyboard-preview':raise ValueError('Private preview scope required')
    if sha(w)!=t['sha256']:raise ValueError('Narration hash mismatch')
    if [x['text'] for x in b['beats']]!=[x['text'] for x in t['clauses']]:raise ValueError('Script and timing differ')
    if t.get('tempo_ratio')!=1:raise ValueError('No retiming permitted')
    with wave.open(str(w)) as f:dur=f.getnframes()/f.getframerate()
    panels=plan['panels']
    if len(panels)!=len(t['clauses']):raise ValueError('Every beat requires one authored panel')
    for i,panel in enumerate(panels):
        if panel['beat_index']!=i or not panel.get('title') or not panel.get('nodes'):raise ValueError('Panel mismatch')
        if len(panel['nodes'])>3:raise ValueError('Too many simultaneous nodes')
    return t,dur,captions(t,dur)

def canvas(panel,path,edition):
    im=Image.new('RGB',(1280,720),'#11161c');d=ImageDraw.Draw(im)
    def text(x,y,s,size=26,fill='#f3f5ed',bold=False):
        font=ImageFont.truetype(resolve_font(bold),size)
        if d.textbbox((0,0),s,font=font)[2]>1170:raise ValueError('Text overflow: '+s)
        d.text((x,y),s,font=font,fill=fill)
    d.rectangle((40,35,45,640),fill='#d1fe17')
    text(70,35,'EZ / 科技与 AI',25,'#d1fe17',True)
    text(950,37,edition,22,'#a2acb6')
    text(72,100,panel['section'],22,'#a2acb6')
    text(70,149,panel['title'],49,bold=True)
    n=len(panel['nodes']);box=(1110-(n-1)*25)//n
    for j,node in enumerate(panel['nodes']):
        x=72+j*(box+25)
        d.rounded_rectangle((x,270,x+box,450),radius=16,fill='#202a33',outline='#36434e',width=2)
        text(x+22,290,f'0{j+1}',25,'#d1fe17',True)
        font=ImageFont.truetype(resolve_font(True),31)
        if d.textbbox((0,0),node,font=font)[2]>box-35:raise ValueError('Node overflow: '+node)
        text(x+22,360,node,31,bold=True)
    text(73,490,panel.get('boundary',''),26,'#d1fe17')
    text(73,552,panel.get('source',''),20,'#a2acb6')
    text(73,588,'编辑示意 · 非产品界面或实测录像',18,'#778693')
    text(890,672,'结构样片 / 待画面审核',18,'#778693')
    im.save(path)

def render(project):
    p=Path(project).resolve()
    names=('voice/narration.wav','voice/timing.json','brief.json','script.json','research/preview-plan.json','research/promotion.json','research/audio-review.json')
    for name in (*names,'engineering-preview'):
        f=p/name
        if f.is_symlink() or not f.resolve().is_relative_to(p):raise ValueError('Unsafe preview path')
    inputs={name:sha(p/name) for name in names}
    plan=read(p/'research/preview-plan.json');t,dur,caps=validate(p,plan)
    if any(sha(p/f)!=s for f,s in inputs.items()):raise ValueError('Inputs changed during validation')
    out=p/'engineering-preview'/('run-'+uuid.uuid4().hex[:12]);out.mkdir(parents=True)
    write(out/'preview-qa.json',{'status':'rendering','inputs':inputs,'formal_film_complete':False})
    fps=25;frames=math.ceil(dur*fps);timeline=[];segments=[]
    for i,(clause,panel) in enumerate(zip(t['clauses'],plan['panels'])):
        start=0 if i==0 else round(clause['raw_start']*fps)
        end=round(t['clauses'][i+1]['raw_start']*fps) if i+1<len(t['clauses']) else frames
        pic=out/f'panel-{i:02}.png';canvas(panel,pic,plan['edition'])
        video=out/f'segment-{i:02}.mp4';seconds=(end-start)/fps
        # Motion applies only to authored graphics. It never claims real action.
        vf=f"scale=1292:726,crop=1280:720:x='6+3*sin(t/4)':y=3,format=yuv420p"
        run(['ffmpeg','-v','error','-y','-loop','1','-framerate',fps,'-i',pic,'-vf',vf,'-frames:v',end-start,'-an','-c:v','libx264','-threads','2','-preset','veryfast','-crf','24',video])
        segments.append(video);timeline.append({'beat_index':i,'start':start/fps,'end':end/fps,'visual_type':'original_editorial_diagram','panel_sha256':sha(pic)})
    (out/'concat.txt').write_text(''.join(f"file '{x.name}'\n" for x in segments))
    run(['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',out/'concat.txt','-c','copy',out/'joined.mp4'])
    header='[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Default,Noto Sans CJK SC,30,&H00F5F5F5,&H000000FF,&H0011161C,&H0011161C,0,0,0,0,100,100,0,0,1,2,0,2,55,55,66,1\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'
    (out/'subtitles.ass').write_text(header+''.join(f'Dialogue: 0,{ass_time(c["start"])},{ass_time(c["end"])},Default,,0,0,0,,{escape(c["text"])}\n' for c in caps))
    target=out/'briefing-storyboard-preview.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-i','joined.mp4','-i',str(p/'voice/narration.wav'),'-vf','ass=subtitles.ass','-map','0:v:0','-map','1:a:0','-t',str(dur),'-c:v','libx264','-threads','2','-preset','veryfast','-crf','23','-c:a','aac','-b:a','192k','-movflags','+faststart',target.name],cwd=out,check=True,capture_output=True)
    run(['ffmpeg','-v','error','-i',target,'-f','null','-'])
    if any(sha(p/f)!=s for f,s in inputs.items()):raise ValueError('Inputs changed while rendering')
    report={'status':'preview_ready_unreviewed','output_file':str(target.relative_to(p)),'scope':'private-storyboard-preview','output_sha256':sha(target),'inputs':inputs,'seconds':dur,'full_decode':True,'source_audio_retimed':False,'captions':'same-synthesis raw timestamp groups; no ASR or character interpolation','actual_listening_verified_by_renderer':False,'formal_film_complete':False,'published':False,'scheduled':False,'rights':'Original editorial diagrams only; no third-party imagery or music in this render','limits':['Diagram-only structure preview, not finished source-footage film','No genuine product screenshots or demonstrations','Human final visual approval still required'],'timeline':timeline,'captions_count':len(caps)}
    write(out/'preview-qa.json',report);return report

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('project');print(json.dumps(render(a.parse_args().project),ensure_ascii=False))
