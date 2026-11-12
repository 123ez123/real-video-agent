"""Render a human-reviewed exact-model demo plan; never infer scene truth."""
from __future__ import annotations
import json,math,re
from pathlib import Path
from .core import PipelineError,probe,run,sha,write_json
from .model_provenance import validate_model_provenance


def number(value,label):
    if isinstance(value,bool) or not isinstance(value,(float,int)) or not math.isfinite(value):
        raise PipelineError(f'{label} must be a finite number')
    return float(value)


def plain(value,label):
    if not isinstance(value,str) or not value.strip() or len(value)>500 or any(c in value for c in '{}\\\r\n'):
        raise PipelineError(f'{label} must be plain text without subtitle control characters')
    return value


def local_file(base,value):
    if not isinstance(value,str): raise PipelineError('File path must be text')
    p=(base/value).resolve()
    if not p.is_relative_to(base) or not p.is_file():raise PipelineError('File must exist inside project directory')
    return p


def validate_plan(project,plan,registry):
    model=plain(plan.get('model'),'model')
    if not isinstance(registry.get('assets'),list) or not registry['assets']:raise PipelineError('Reviewed asset registry required')
    assets={a.get('id'):a for a in registry['assets']}
    if len(assets)!=len(registry['assets']) or None in assets:raise PipelineError('Asset ids must be unique')
    segments=plan.get('segments')
    if not isinstance(segments,list) or not 1<=len(segments)<=60:raise PipelineError('Need 1–60 reviewed segments')
    checked=[]
    for seg in segments:
        if not isinstance(seg,dict) or seg.get('asset_id') not in assets:raise PipelineError('Unknown asset')
        asset=assets[seg['asset_id']];proof=validate_model_provenance(asset,model)
        media=local_file(project,asset['file'])
        if sha(media)!=proof['asset_sha256']:raise PipelineError('Reviewed video bytes have changed')
        if seg.get('narration_scene_reviewed') is not True:raise PipelineError('Narration-to-scene human review required')
        plain(seg.get('review_note'),'review note');plain(seg.get('label'),'segment label')
        start=number(seg.get('source_start'),'source_start');length=number(seg.get('duration'),'duration')
        if start<0 or not .5<=length<=120:raise PipelineError('Invalid source range')
        meta=probe(media);total=float(meta['format']['duration'])
        if start+length>total+.025:raise PipelineError('Source range exceeds video')
        reviewed=asset.get('reviewed_ranges',[])
        if not any(isinstance(r,dict) and number(r.get('start'),'reviewed start')<=start and number(r.get('end'),'reviewed end')>=start+length for r in reviewed):raise PipelineError('Consumed source range has not been human-reviewed')
        if not any(s.get('codec_type')=='video' for s in meta['streams']):raise PipelineError('Source has no video')
        audio=local_file(project,seg.get('audio_file'));audio_meta=probe(audio)
        if not any(s.get('codec_type')=='audio' for s in audio_meta['streams']):raise PipelineError('Narration has no audio')
        if float(audio_meta['format']['duration'])>length+.025:raise PipelineError('Narration exceeds segment; do not truncate speech')
        captions=seg.get('captions');last=0
        if not isinstance(captions,list) or not captions:raise PipelineError('Measured captions required')
        for c in captions:
            a=number(c.get('start'),'caption start');b=number(c.get('end'),'caption end');plain(c.get('text'),'caption text')
            if a<last or b<=a or b>length:raise PipelineError('Captions overlap or exceed segment')
            last=b
        checked.append((seg,asset,media,audio,length))
    if sum(x[-1] for x in checked)>600:raise PipelineError('Demo exceeds ten minutes')
    return checked


def stamp(s):return f'{int(s//3600)}:{int(s//60)%60:02}:{s%60:05.2f}'
HEADER='''[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
WrapStyle: 2
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Noto Sans CJK SC,27,&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,1,0,2,25,25,20,1
Style: Label,Noto Sans CJK SC,20,&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,1,0,7,25,25,12,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
'''

def render_demo(project):
    project=Path(project).resolve();plan=json.loads(local_file(project,'demo-plan.json').read_text())
    registry=json.loads(local_file(project,'reviewed-assets.json').read_text())
    from .official_media import load_discovery
    discovery=load_discovery(project)
    acquisition=local_file(project,'acquisition.json')
    if registry.get('acquisition_sha256')!=sha(acquisition):raise PipelineError('Acquisition changed after source review')
    if json.loads(acquisition.read_text()).get('discovery_sha256')!=sha(local_file(project,'discovery.json')):raise PipelineError('Discovery changed after acquisition')
    checked=validate_plan(project,plan,registry)
    out=project/'rendered'
    if out.is_symlink():raise PipelineError('Output directory cannot be symlink')
    out.mkdir(exist_ok=True)
    for p in out.iterdir():
        if p.is_symlink():raise PipelineError('Output symlinks forbidden')
    records=[]
    for i,(seg,asset,media,audio,length) in enumerate(checked):
        label=f"{plan['model']} · {seg['label']} | 官方生成演示 · 非独立复测"
        events=[f'Dialogue: 0,0:00:00.00,{stamp(length)},Label,,0,0,0,,{label}']
        events += [f"Dialogue: 0,{stamp(c['start'])},{stamp(c['end'])},Default,,0,0,0,,{c['text']}" for c in seg['captions']]
        ass=out/f'segment-{i:03}.ass';ass.write_text(HEADER+'\n'.join(events)+'\n')
        # Reject path metacharacters rather than interpolate ambiguous FFmpeg filters.
        if any(c in str(ass) for c in "':,;[]\\"):raise PipelineError('Unsupported filter path characters')
        vf=f'scale=1120:600:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=1280:720:(ow-iw)/2:45,setsar=1,ass={ass}'
        target=out/f'segment-{i:03}.mp4'
        run(['ffmpeg','-v','error','-y','-ss',seg['source_start'],'-i',media,'-i',audio,'-map','0:v:0','-map','1:a:0','-t',length,'-vf',vf,'-af','loudnorm=I=-16:TP=-1.5:LRA=9,apad','-c:v','libx264','-preset','veryfast','-crf','22','-pix_fmt','yuv420p','-r','24','-c:a','aac','-b:a','128k','-ar','48000',target])
        records.append({'segment':i,'asset_id':asset['id'],'source_url':asset['model_provenance']['primary_source_url'],'source_start':seg['source_start'],'source_end':seg['source_start']+length,'source_sha256':sha(media),'audio_sha256':sha(audio),'review_note':seg['review_note'],'rendered_sha256':sha(target)})
    concat=out/'concat.txt';concat.write_text(''.join(f"file 'segment-{i:03}.mp4'\n" for i in range(len(checked))))
    final=out/'official-demo.mp4'
    run(['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',concat,'-c','copy','-movflags','+faststart',final])
    decode=run(['ffmpeg','-v','error','-i',final,'-f','null','-'])
    if decode.stderr.strip():raise PipelineError('Output has decode warnings')
    report={'output':str(final),'sha256':sha(final),'probe':probe(final),'segments':records,'decode':'passed','semantic_verification':'human-reviewed declarations only, no automated visual truth verification','publication_authorized':False}
    write_json(out/'render-report.json',report)
    return report
