"""Measured per-clause narration using explicitly selected free online TTS.

This records synthesis/timing evidence, never claims a human listening review.
"""
import asyncio
import hashlib
import json
from pathlib import Path
import subprocess
import wave

import numpy as np

from .download_support import digest, write_json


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
    out=project/'voice';out.mkdir(exist_ok=True)
    chunks=[];clauses=[];position=0
    for index,text in enumerate(script['clauses']):
        config={'text':text,'voice':script['voice'],'rate':script['rate'],'pitch':script.get('pitch','+0Hz'),'provider':'edge-tts'}
        identity=hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()
        mp3=out/f'{index:03}.mp3';wav=out/f'{index:03}.wav';record=out/f'{index:03}.json'
        prior=json.loads(record.read_text(encoding='utf-8')) if record.exists() else {}
        if not (mp3.exists() and prior.get('identity')==identity and prior.get('sha256')==digest(mp3)):
            stream=edge_tts.Communicate(text,voice=script['voice'],rate=script['rate'],pitch=config['pitch'],boundary='WordBoundary')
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
        trim_start=max(0,(int(active[0])-4)*480)
        samples=samples[trim_start:min(len(samples),(int(active[-1])+6)*480)]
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
        clauses.append({'index':index,'text':text,'raw_start':position,'raw_end':position+length,'raw_seconds':length,'words':words})
        gap=script.get('gap_seconds',.12)
        chunks.extend([samples,np.zeros(round(gap*48000),dtype=np.float32)]);position+=length+gap
        print(f'voice {index+1}/{len(script["clauses"])}: {length:.2f}s',flush=True)
    raw=out/'narration-raw.wav';write_wav(raw,np.concatenate(chunks))
    target=58.6;ratio=position/target
    minimum=script.get('minimum_tempo_ratio',.85)
    if not minimum<=ratio<=1.22:raise ValueError(f'Script must be revised: retiming ratio {ratio:.3f} outside {minimum}..1.22; energetic mode never slows voice to fill time')
    final=out/'narration.wav'
    command(['ffmpeg','-v','error','-y','-i',raw,'-af',f'atempo={ratio:.9f},apad,atrim=duration={target}','-ac','1','-ar','48000',final])
    for clause in clauses:
        clause['start']=.35+clause['raw_start']/ratio
        clause['end']=.35+clause['raw_end']/ratio
        for word in clause['words']:
            word['start']=.35+word['raw_start']/ratio
            word['end']=.35+word['raw_end']/ratio
    report={'provider':'edge-tts free online','voice':script['voice'],'rate':script['rate'],'raw_seconds':position,
            'tempo_ratio':ratio,'target_speech_seconds':target,'start_offset':.35,'clauses':clauses,
            'timing_method':'TTS WordBoundary metadata, adjusted for measured silence trim and global tempo; not human listening or independent forced alignment',
            'subjective_listening_verified':False,'sha256':digest(final)}
    write_json(out/'timing.json',report)
    return report


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('project');p.add_argument('--free-online',action='store_true');a=p.parse_args()
    print(json.dumps(asyncio.run(prepare(a.project,allow_free_online=a.free_online)),ensure_ascii=True))
