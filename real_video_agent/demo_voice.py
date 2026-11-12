"""Optional local MeloTTS/sherpa-onnx adapter for reviewed demo scripts.
Dependencies and model files are supplied by caller; this module never downloads
models, installs packages, or calls paid services.
"""
import argparse,json,math
from pathlib import Path
from .core import PipelineError,run,write_json
from .demo_renderer import plain,number

def prepare_voice(project,model_dir):
    try:import numpy as np;import sherpa_onnx;import soundfile as sf
    except ImportError as e:raise PipelineError('Install/configure optional sherpa-onnx, numpy and soundfile in the chosen environment') from e
    project=Path(project).resolve();m=Path(model_dir).resolve()
    for name in ['model.onnx','lexicon.txt','tokens.txt','dict','date.fst','number.fst','phone.fst']:
        if not (m/name).exists():raise PipelineError('Missing local MeloTTS model component: '+name)
    from .official_media import managed
    plan_path=managed(project,'demo-plan.json')
    script=json.loads((project/'demo-script.json').read_text())
    if not isinstance(script,dict):raise PipelineError('Demo script must be an object')
    plain(script.get('model'),'model')
    if not isinstance(script.get('segments'),list) or not 1<=len(script['segments'])<=60:raise PipelineError('Need 1–60 script segments')
    for s in script['segments']:
        if not isinstance(s,dict):raise PipelineError('Each segment must be an object')
        if not isinstance(s.get('texts'),list) or not s['texts']:raise PipelineError('Each segment requires short spoken clauses')
        if not .5<=number(s.get('duration'),'duration')<=120:raise PipelineError('Invalid segment duration')
        for t in s['texts']:plain(t,'spoken clause')
    a=project/'voice'
    if a.is_symlink():raise PipelineError('Voice output cannot be symlink')
    a.mkdir(exist_ok=True)
    if any(f.is_symlink() for f in a.iterdir()):raise PipelineError('Voice output symlinks forbidden')
    config=sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(vits=sherpa_onnx.OfflineTtsVitsModelConfig(model=str(m/'model.onnx'),lexicon=str(m/'lexicon.txt'),tokens=str(m/'tokens.txt'),dict_dir=str(m/'dict')),num_threads=2,provider='cpu'),rule_fsts=','.join(str(m/f) for f in ['date.fst','number.fst','phone.fst']),max_num_sentences=1)
    tts=sherpa_onnx.OfflineTts(config);segments=[]
    for i,s in enumerate(script['segments']):
        parts=[];spans=[];pos=0;sample_rate=None
        for text in s['texts']:
            z=tts.generate(text,sid=0,speed=.9);x=np.asarray(z.samples,dtype=np.float32);sr=z.sample_rate
            if type(sr) is not int or not 8000<=sr<=192000 or x.ndim!=1 or not len(x) or not np.isfinite(x).all():
                raise PipelineError('TTS returned invalid samples or sample rate')
            if sample_rate is not None and sr!=sample_rate:raise PipelineError('TTS sample rate changed between clauses')
            sample_rate=sr
            hop=int(sr*.01);en=np.array([np.sqrt(np.mean(x[j:j+hop]**2)) for j in range(0,len(x),hop)])
            nz=np.where(en>max(.002,float(en.max())*.025))[0]
            if not len(nz):raise PipelineError('TTS returned silent audio')
            x=x[max(0,(nz[0]-5)*hop):min(len(x),(nz[-1]+6)*hop)]
            st=pos/sr;parts.append(x);pos+=len(x);spans.append({'start':st,'end':pos/sr,'text':text})
            gap=np.zeros(round(sr*.13));parts.append(gap);pos+=len(gap)
        duration=pos/sr;tempo=max(.85,duration/(s['duration']-.15))
        if tempo>1.35:raise PipelineError('Spoken text is too long; shorten reviewed script instead of excessive speedup')
        raw=a/f'{i:03}-raw.wav';final=a/f'{i:03}.wav';sf.write(raw,np.concatenate(parts),sr,subtype='PCM_16')
        run(['ffmpeg','-v','error','-y','-i',raw,'-af',f'atempo={tempo}','-ar','48000',final])
        from .core import duration as measured_duration
        measured=measured_duration(final)
        if not math.isfinite(measured) or measured<=0:raise PipelineError('Prepared speech duration is invalid')
        if measured>s['duration']+.025:raise PipelineError('Prepared speech exceeds requested segment')
        segments.append({**{k:v for k,v in s.items() if k!='texts'},'audio_file':final.relative_to(project).as_posix(),'captions':[{'start':p['start']/tempo,'end':p['end']/tempo,'text':p['text']} for p in spans],'voice_method':'MeloTTS via sherpa-onnx; measured per-clause audio boundaries, not ASR','audio_tempo':tempo})
    plan={**{k:v for k,v in script.items() if k!='segments'},'segments':segments}
    write_json(plan_path,plan);return {'project':str(project),'segments':len(segments),'plan':'demo-plan.json','subjective_listening_verified':False}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('project');p.add_argument('--model-dir',required=True);a=p.parse_args()
    print(json.dumps(prepare_voice(a.project,a.model_dir),ensure_ascii=False))
