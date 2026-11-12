"""Source-specific multi-asset daily news preview compositor.

Only creates a local editorial review preview. Source authenticity, dates and
rights basis are explicit project data, never inferred from a download URL.
"""
import argparse
import json
import math
from pathlib import Path
import re
import subprocess
from datetime import date
from PIL import Image, ImageDraw, ImageFont
from .core import ROOT, PipelineError, run, probe, duration, sha, write_json, read_json, ass_time, ass_escape, validate_script

FONT='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
BOLD='/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'
BG='#131820'; CREAM='#ece5d6'; ORANGE='#ff9955'; GRAY='#9ea9b5'


def text(draw,xy,value,size=32,fill=CREAM,bold=False):
    draw.text(xy,value,font=ImageFont.truetype(BOLD if bold else FONT,size),fill=fill)


def source_card(path, source_name, headline, bullets, source_url, published_at):
    """A labeled editorial summary card, never a fabricated browser screenshot."""
    im=Image.new('RGB',(1270,640),'#f3f0e8');d=ImageDraw.Draw(im)
    text(d,(60,45),source_name+'  /  官方公告要点',30,'#404751',True)
    # Wrap long headlines deliberately; fit before drawing.
    heading=[headline[i:i+25] for i in range(0,len(headline),25)][:2]
    for i,line in enumerate(heading):text(d,(60,115+i*60),line,47,'#1b2027',True)
    for i,b in enumerate(bullets[:4]):
        text(d,(65,300+i*62),'• '+b,32,'#333b45')
    compact_url=source_url.replace('https://','').replace('http://','')
    text(d,(60,570),compact_url[:72]+'  ·  '+published_at,21,'#687079')
    im.save(path)


def make_overlay(path,item,edition):
    im=Image.new('RGBA',(1920,1080),(0,0,0,0));d=ImageDraw.Draw(im)
    d.rectangle((0,0,1920,250),fill=BG);d.rectangle((0,920,1920,1080),fill=BG)
    d.rectangle((0,250,70,920),fill=BG);d.rectangle((1370,250,1920,920),fill=BG)
    d.rectangle((70,250,1370,920),outline=CREAM,width=4)
    d.rectangle((70,250,82,920),fill=ORANGE)
    text(d,(75,35),'AI 新闻雷达',32,ORANGE,True)
    text(d,(1455,40),edition+'  /  日报预览',24,GRAY)
    text(d,(76,108),item['kicker'],28,ORANGE,True)
    text(d,(75,153),item['headline'],53,CREAM,True)
    text(d,(1425,294),'今日看点',31,ORANGE,True)
    for i,b in enumerate(item['bullets']):
        text(d,(1425,365+i*102),f'0{i+1}',23,GRAY)
        lines=b.split('|')
        for j,line in enumerate(lines):text(d,(1480,360+i*102+j*39),line,30,CREAM,True)
    text(d,(1425,735),item.get('caution',''),23,GRAY)
    text(d,(1425,820),'MeloTTS 开源中文旁白',22,GRAY)
    text(d,(1425,856),'仅供审阅 · 未自动发布',22,GRAY)
    text(d,(87,930),item['credit'],22,GRAY)
    im.save(path)


def wrap_captions(value,max_chars=22):
    # Sentence/phrase punctuation boundaries first; no claim of word-level ASR.
    clauses=re.split(r'(?<=[，。！？：；])',value)
    chunks=[];current=''
    for clause in clauses:
        if not clause:continue
        if len(current)+len(clause)<=max_chars:current+=clause
        else:
            if current:chunks.append(current)
            while len(clause)>max_chars:
                chunks.append(clause[:max_chars]);clause=clause[max_chars:]
            current=clause
    if current:chunks.append(current)
    return chunks


def render_news(project,target_seconds=60.0):
    project=Path(project).resolve();out=project/'output';out.mkdir(exist_ok=True,parents=True)
    plan=read_json(project/'news-project.json');script=read_json(project/'script.json')['sentences']
    if plan.get('usage')!='private-editorial-preview':raise PipelineError('News compositor is limited to local editorial review')
    sources=plan['sources'];source_ids={s['id'] for s in sources}
    if len(source_ids)<3:raise PipelineError('News preview requires at least three verified sources')
    try:
        edition=date.fromisoformat(plan['edition_date'])
        published=[date.fromisoformat(s['published_at']) for s in sources]
    except (ValueError, TypeError):raise PipelineError('Source and edition dates must be ISO dates')
    if any(d>edition for d in published):raise PipelineError('Future source date is not allowed')
    validate_script({'sentences':script},source_ids)
    for s in script:
        if not set(s['source_ids'])<=source_ids:raise PipelineError('Unknown narration source')
    assets=plan['assets']
    source_map={s['id']:s for s in sources}
    for aid,a in assets.items():
        if a['kind']=='source-card':
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,60}',aid):raise PipelineError('Unsafe card ID')
            src=source_map[a['source_id']];card=a['card'];card_path=out/(aid+'.png')
            source_card(card_path,src['name'],card['headline'],card['bullets'],src['url'],src['published_at'])
            a['file']=str(card_path.relative_to(ROOT));a['kind']='image';a['not_a_screenshot']=True
    for a in assets.values():
        path=(ROOT/a['file']).resolve()
        if not path.is_relative_to(ROOT) or not path.exists():raise PipelineError('Missing/unsafe source asset')
        if a['source_id'] not in source_ids or a.get('rights_basis')!='brief attributed editorial excerpt':raise PipelineError('Missing editorial review basis')
        a['sha256']=sha(path)
        a['resolved_path']=str(path)
    raw_total=sum(duration(out/f"voice-{s['id']}.wav") for s in script)
    # Aim at 59s speech plus 1s closing hold; preserve pitch.
    ratio=raw_total/(target_seconds-1)
    if not .70<=ratio<=1.30:raise PipelineError(f'Narration length {raw_total:.1f}s needs script rewrite, not extreme speed change')
    timeline=[];cursor=0.;audio_paths=[]
    for s in script:
        raw=out/f"voice-{s['id']}.wav";timed=out/f"timed-{s['id']}.wav"
        run(['ffmpeg','-v','error','-y','-i',raw,'-af',f'atempo={ratio:.8f}','-ar','48000','-ac','1',timed])
        dur=duration(timed);timeline.append({**s,'start':cursor,'end':cursor+dur,'duration':dur});cursor+=dur;audio_paths.append(timed)
    audio_list=out/'audio-list.txt';audio_list.write_text(''.join(f"file '{p.name}'\n" for p in audio_paths))
    run(['ffmpeg','-v','error','-y','-f','concat','-safe','1','-i',audio_list,'-c:a','pcm_s16le',out/'narration.wav'])
    scenes=[];rendered=[];frames_total=0
    for item in timeline:
        config=plan['segments'][item['id']]
        overlay=out/f"overlay-{item['id']}.png";make_overlay(overlay,config,plan['edition_date'])
        ids=config['visuals'];segment_frames=round(item['end']*25)-frames_total
        for i,aid in enumerate(ids):
            a=assets[aid];remaining=segment_frames-sum(x['frames'] for x in scenes if x['sentence_id']==item['id'])
            frames=remaining if i==len(ids)-1 else max(1,round(segment_frames/len(ids)))
            sec=frames/25;target=out/f'news-shot-{len(scenes):02d}.mp4'
            source=a['resolved_path'];cmd=['ffmpeg','-v','error','-y']
            if a['kind']=='image':cmd+=['-loop','1','-framerate','25','-i',source]
            else:
                start=a.get('start',0);available=duration(source)-start
                if sec>available:raise PipelineError('No source-video looping allowed in news preview')
                cmd+=['-ss',str(start),'-i',source]
            cmd+=['-loop','1','-framerate','25','-i',overlay]
            graph='[0:v]scale=1280:650:force_original_aspect_ratio=decrease,pad=1280:650:(ow-iw)/2:(oh-ih)/2:color=0x131820,setsar=1,pad=1920:1080:85:260:color=0x131820[base];[base][1:v]overlay=0:0,format=yuv420p[v]'
            cmd+=['-filter_complex',graph,'-map','[v]','-an','-r','25','-frames:v',str(frames),'-c:v','libx264','-preset','veryfast','-crf','20',target]
            run(cmd,timeout=180)
            scenes.append({'sentence_id':item['id'],'asset_id':aid,'source_id':a['source_id'],'frames':frames,'duration':sec,'real_media_kind':a['kind'],'looped':False})
            rendered.append(target);frames_total+=frames
    concat=out/'video-list.txt';concat.write_text(''.join(f"file '{p.name}'\n" for p in rendered))
    run(['ffmpeg','-v','error','-y','-f','concat','-safe','1','-i',concat,'-c','copy',out/'news-joined.mp4'])
    ass='''[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\nWrapStyle: 2\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Default,Noto Sans CJK SC,46,&H00F5F5F5,&H000000FF,&H00131820,&H00000000,-1,0,0,0,100,100,0,0,1,2,0,2,110,110,49,1\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'''
    captions=[]
    for s in timeline:
        chunks=wrap_captions(s['text']);start=s['start'];total=sum(len(x) for x in chunks)
        for chunk in chunks:
            end=start+s['duration']*len(chunk)/total
            ass+=f'Dialogue: 0,{ass_time(start)},{ass_time(end)},Default,,0,0,0,,{ass_escape(chunk)}\n'
            captions.append({'start':start,'end':end,'text':chunk});start=end
    (out/'news-subtitles.ass').write_text(ass)
    filename=f"AI新闻雷达-{plan['edition_date']}.mp4"
    cmd=['ffmpeg','-v','error','-y','-i','news-joined.mp4','-i','narration.wav','-vf','ass=news-subtitles.ass,tpad=stop_mode=clone:stop_duration=1','-af','loudnorm=I=-16:TP=-1.5:LRA=11,apad=pad_dur=1','-t',str(target_seconds),'-map','0:v:0','-map','1:a:0','-c:v','libx264','-preset','veryfast','-crf','20','-c:a','aac','-b:a','192k','-ar','48000','-movflags','+faststart',filename]
    p=subprocess.run(cmd,cwd=out,text=True,capture_output=True,timeout=240)
    if p.returncode:raise PipelineError(p.stderr[-2000:])
    target=out/filename;media=probe(target)
    dec=run(['ffmpeg','-v','error','-i',target,'-f','null','-'])
    v=next(s for s in media['streams'] if s['codec_type']=='video');a=next(s for s in media['streams'] if s['codec_type']=='audio')
    vol=run(['ffmpeg','-hide_banner','-i',target,'-vn','-af','volumedetect','-f','null','-']).stderr
    mean=float(re.search(r'mean_volume: ([-\d.]+) dB',vol).group(1));peak=float(re.search(r'max_volume: ([-\d.]+) dB',vol).group(1))
    checks={'full_decode':not dec.stderr.strip(),'1080p':v['width']==1920 and v['height']==1080,'h264_aac':v['codec_name']=='h264' and a['codec_name']=='aac','approximately_one_minute':abs(float(media['format']['duration'])-60)<.3,'three_verified_sources':len(source_ids)>=3,'multiple_distinct_assets':len({s['asset_id'] for s in scenes})>=6,'no_source_video_looping':all(not s['looped'] for s in scenes),'audible_not_clipping':mean>-35 and peak<=-.1,'caption_bounds':all(0<=c['start']<c['end']<=60 for c in captions)}
    report={'checks':checks,'passed':all(checks.values()),'duration':float(media['format']['duration']),'sha256':sha(target),'audio_mean_db':mean,'audio_peak_db':peak,'tts':'MeloTTS zh-en via sherpa-onnx, local CPU','speech_retiming_ratio':ratio,'raw_narration_seconds':raw_total,'sources':sources,'scenes':scenes,'captions':captions,'limits':['No human listening interface available; waveform checks do not prove pronunciation quality','Subtitles phrase-timed, not forced aligned','Source-specific editorial plan, not automatic visual-model selection','Official videos are illustrative demos, not product availability proof','Brief attributed editorial excerpts; review rights again before publication'],'published':False}
    write_json(out/'news-qa.json',report);write_json(out/'news-timeline.json',timeline)
    if not report['passed']:raise PipelineError('News QA failed')
    print(json.dumps({'video':str(target),'duration':report['duration'],'qa':report['passed'],'sha256':report['sha256']},ensure_ascii=False))
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('project');a=p.parse_args();render_news(a.project)
