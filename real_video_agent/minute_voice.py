"""Measured per-clause narration using explicitly selected free online TTS.

This records synthesis/timing evidence, never claims a human listening review.
"""
import asyncio
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import wave

import numpy as np

from .download_support import digest, write_json


# These are bounded delivery controls supported by the free provider, not
# emotion/style tags or a claim that the resulting performance was listened to.
NATURAL_PROSODY = {
    'hook': {'rate': '+14%', 'pitch': '+3Hz', 'gap_seconds': .18},
    'evidence': {'rate': '+10%', 'pitch': '+1Hz', 'gap_seconds': .12},
    'turn': {'rate': '+8%', 'pitch': '+1Hz', 'gap_seconds': .22},
    'verdict': {'rate': '+9%', 'pitch': '+0Hz', 'gap_seconds': .20},
}


def resolve_prosody(script):
    """Resolve and validate the entire script before making a network request."""
    profile=script.get('voice_profile', 'legacy')
    if profile not in ('legacy', 'expressive_natural'):
        raise ValueError(f'Unknown voice profile: {profile}')
    texts=script['clauses']
    if not texts or any(not isinstance(t,str) or not t.strip() for t in texts):
        raise ValueError('Voice needs nonempty narration clauses')
    if profile=='legacy':
        if 'prosody' in script:raise ValueError('Per-clause prosody requires expressive_natural')
        return [dict(intent='legacy',rate=script['rate'],pitch=script.get('pitch','+0Hz'),
                     gap_seconds=script.get('gap_seconds',.12)) for _ in texts]
    supplied=script.get('prosody')
    if supplied is not None and (not isinstance(supplied,list) or len(supplied)!=len(texts)):
        raise ValueError('Prosody must have exactly one entry per narration clause')
    result=[]
    for index in range(len(texts)):
        default='hook' if index==0 else 'verdict' if index==len(texts)-1 else 'evidence'
        entry=supplied[index] if supplied is not None else default
        if isinstance(entry,str):entry={'intent':entry}
        if not isinstance(entry,dict) or set(entry)-{'intent','rate','pitch','gap_seconds'}:
            raise ValueError('Prosody entry needs intent and optional rate, pitch, gap_seconds')
        intent=entry.get('intent',default)
        if not isinstance(intent,str) or intent not in NATURAL_PROSODY:raise ValueError(f'Unknown prosody intent: {intent}')
        row=dict(intent=intent,**NATURAL_PROSODY[intent]);row.update(entry)
        rate=re.fullmatch(r'\+(\d+)%',str(row['rate']))
        pitch=re.fullmatch(r'\+(\d+)Hz',str(row['pitch']))
        if not rate or not 6<=int(rate[1])<=14:
            raise ValueError('Natural voice rate must be +6% through +14%')
        if not pitch or not 0<=int(pitch[1])<=3:
            raise ValueError('Natural voice pitch must be +0Hz through +3Hz')
        gap=row['gap_seconds']
        if isinstance(gap,bool) or not isinstance(gap,(int,float)) or not math.isfinite(gap) or not .10<=gap<=.22:
            raise ValueError('Natural voice gap must be 0.10 through 0.22 seconds')
        result.append(row)
    return result


def synthesis_config(script, text, delivery):
    """Only synthesis-affecting controls enter the audio cache identity."""
    return dict(text=text,voice=script['voice'],rate=delivery['rate'],pitch=delivery['pitch'],provider='edge-tts')


def synthesis_identity(config):
    return hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()


def retiming_plan(script, raw_seconds):
    """Natural mode rewrites outliers rather than stretching or crushing speech."""
    if not math.isfinite(raw_seconds) or raw_seconds<=0:raise ValueError('Voice duration must be positive and finite')
    target=58.6
    if script.get('voice_profile')=='expressive_natural':
        ratio=max(1.0,raw_seconds/target)
        if raw_seconds<56 or ratio>1.03:
            action='expand the evidence-bound narration' if raw_seconds<56 else 'shorten the narration'
            raise ValueError(f'Script must be revised: natural delivery is {raw_seconds:.3f}s; expected 56.0..{target*1.03:.3f}s. {action}; no slowdown or more than 3% global speedup allowed')
    else:
        ratio=raw_seconds/target;minimum=script.get('minimum_tempo_ratio',.85)
        if not minimum<=ratio<=1.22:
            raise ValueError(f'Script must be revised: retiming ratio {ratio:.3f} outside {minimum}..1.22; energetic mode never slows voice to fill time')
    return dict(target_seconds=target,tempo_ratio=ratio,speech_seconds=raw_seconds/ratio,
                tail_padding_seconds=max(0,target-raw_seconds/ratio))


def command(args):
    result = subprocess.run([str(x) for x in args], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180)
    if result.returncode: raise RuntimeError(result.stderr[-3000:])
    return result


def read_wav(path):
    with wave.open(str(path),'rb') as f:
        if (f.getnchannels(), f.getsampwidth(), f.getframerate()) != (1,2,48000):
            raise ValueError('Expected mono 48kHz PCM16')
        return np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').astype(np.float32)/32768


def write_wav(path,samples):
    with wave.open(str(path),'wb') as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(48000)
        f.writeframes((np.clip(samples,-.999,.999)*32767).astype('<i2').tobytes())


async def prepare(project, *, allow_free_online=False):
    if not allow_free_online: raise ValueError('This voice route requires explicit free-online selection')
    import edge_tts
    project=Path(project).resolve(); script=json.loads((project/'script.json').read_text(encoding='utf-8'))
    delivery=resolve_prosody(script)
    out=project/'voice';out.mkdir(exist_ok=True)
    chunks=[];clauses=[];position=0
    for index,text in enumerate(script['clauses']):
        prosody=delivery[index];config=synthesis_config(script,text,prosody)
        identity=synthesis_identity(config)
        mp3=out/f'{index:03}.mp3';wav=out/f'{index:03}.wav';record=out/f'{index:03}.json'
        prior=json.loads(record.read_text(encoding='utf-8')) if record.exists() else {}
        if not (mp3.exists() and prior.get('identity')==identity and prior.get('sha256')==digest(mp3)):
            stream=edge_tts.Communicate(text,voice=config['voice'],rate=config['rate'],pitch=config['pitch'],boundary='WordBoundary')
            boundaries=[]
            with mp3.open('wb') as f:
                async for chunk in stream.stream():
                    if chunk['type']=='audio':f.write(chunk['data'])
                    elif chunk['type']=='WordBoundary':boundaries.append(chunk)
            write_json(record,{'identity':identity,'config':config,'sha256':digest(mp3),'boundaries':boundaries})
        command(['ffmpeg','-v','error','-y','-i',mp3,'-ac','1','-ar','48000','-c:a','pcm_s16le',wav])
        samples=read_wav(wav)
        envelope=np.array([np.sqrt(np.mean(samples[i:i+480]**2)) for i in range(0,len(samples),480)])
        active=np.where(envelope>max(.002,float(envelope.max())*.018))[0]
        if not len(active):raise ValueError('TTS returned silence')
        natural=script.get('voice_profile')=='expressive_natural'
        trim_start=max(0,(int(active[0])-(6 if natural else 4))*480)
        samples=samples[trim_start:min(len(samples),(int(active[-1])+(9 if natural else 6))*480)]
        length=len(samples)/48000
        metadata=json.loads(record.read_text(encoding='utf-8'))
        words=[];cursor=0
        for word in metadata['boundaries']:
            at=text.find(word['text'],cursor)
            if at<0:raise ValueError('TTS word metadata does not match script')
            cursor=at+len(word['text'])
            words.append({'text':word['text'],'char_start':at,'char_end':cursor,
                          'raw_start':position+max(0,word['offset']/1e7-trim_start/48000),
                          'raw_end':position+min(length,(word['offset']+word['duration'])/1e7-trim_start/48000)})
        gap=prosody['gap_seconds']
        if natural and index==len(script['clauses'])-1:gap=0
        clauses.append({'index':index,'text':text,'raw_start':position,'raw_end':position+length,'raw_seconds':length,'words':words,
                        'delivery':dict(prosody),'applied_gap_seconds':gap,'synthesis_identity':identity})
        chunks.extend([samples,np.zeros(round(gap*48000),dtype=np.float32)]);position+=length+gap
        print(f'voice {index+1}/{len(script["clauses"])}: {length:.2f}s',flush=True)
    raw=out/'narration-raw.wav';write_wav(raw,np.concatenate(chunks))
    write_json(out/'delivery-review.json',dict(voice_profile=script.get('voice_profile','legacy'),raw_seconds=position,
        clauses=[{k:c[k] for k in ('index','raw_seconds','delivery','applied_gap_seconds')} for c in clauses],
        subjective_listening_verified=False))
    retiming=retiming_plan(script,position);target=retiming['target_seconds'];ratio=retiming['tempo_ratio']
    final=out/'narration.wav'
    command(['ffmpeg','-v','error','-y','-i',raw,'-af',f'atempo={ratio:.9f},apad,atrim=duration={target}','-ac','1','-ar','48000',final])
    for clause in clauses:
        clause['start']=.35+clause['raw_start']/ratio
        clause['end']=.35+clause['raw_end']/ratio
        for word in clause['words']:
            word['start']=.35+word['raw_start']/ratio
            word['end']=.35+word['raw_end']/ratio
    report={'provider':'edge-tts free online','voice':script['voice'],
            'rate':'per-clause' if script.get('voice_profile')=='expressive_natural' else script['rate'],'raw_seconds':position,
            'voice_profile':script.get('voice_profile','legacy'),'retiming':retiming,
            'tempo_ratio':ratio,'target_speech_seconds':target,'start_offset':.35,'clauses':clauses,
            'timing_method':'TTS WordBoundary metadata, adjusted for measured silence trim and global tempo; not human listening or independent forced alignment',
            'subjective_listening_verified':False,'sha256':digest(final)}
    write_json(out/'timing.json',report)
    return report


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('project');p.add_argument('--free-online',action='store_true');a=p.parse_args()
    print(json.dumps(asyncio.run(prepare(a.project,allow_free_online=a.free_online)),ensure_ascii=True))
