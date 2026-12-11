"""Measured per-clause narration using explicitly selected free online TTS.

This records synthesis/timing evidence, never claims a human listening review.
"""
import asyncio
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import wave

import numpy as np

from .download_support import digest, write_json
from . import fish_voice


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
    provider=script.get('voice_provider','edge-tts')
    if provider=='elevenlabs':
        return [dict(intent='channel',gap_seconds=.12) for _ in texts]
    if provider not in ('edge-tts','fish'):
        raise ValueError('Voice provider must be edge-tts or fish')
    fish=provider=='fish'
    if fish:
        fish_voice.voice_options(script)
    if profile=='legacy' and not fish:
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
        fields={'intent','emphasis','gap_seconds'} if fish else {'intent','rate','pitch','gap_seconds'}
        if not isinstance(entry,dict) or set(entry)-fields:
            raise ValueError(f'Prosody entry has unsupported fields for {provider}')
        intent=entry.get('intent',default)
        if not isinstance(intent,str) or intent not in NATURAL_PROSODY:raise ValueError(f'Unknown prosody intent: {intent}')
        if fish:
            row=dict(intent=intent, style=fish_voice.STYLES[intent], speed=1.0,
                     gap_seconds=NATURAL_PROSODY[intent]['gap_seconds'])
            row.update(entry)
        else:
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
    if script.get('voice_provider')=='elevenlabs':
        from .channel_voice import synthesis_config as channel_synthesis_config
        return channel_synthesis_config(script,text)
    if script.get('voice_provider')=='fish':
        return fish_voice.synthesis_config(script,text,delivery)
    return dict(text=text,voice=script['voice'],rate=delivery['rate'],pitch=delivery['pitch'],provider='edge-tts')


def synthesis_identity(config):
    return hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()



def cached_synthesis(project, index, config):
    """Return a byte-bound reusable clause, or None; never read credentials.

    Shared by preparation and read-only recovery planning so progress cannot
    claim reuse that the actual synthesizer would reject. A broken/partial
    record is a cache miss, not an instruction to trust or delete the audio.
    """
    root=Path(project).resolve()
    out=root/'voice'
    provider=config.get('provider')
    encoded=out/(f'{index:03}-{provider}.wav' if provider in ('fish','elevenlabs') else f'{index:03}.mp3')
    record=out/f'{index:03}.json'
    if any(not path.resolve().is_relative_to(root) for path in (out,encoded,record)):
        raise ValueError('Voice cache paths must stay inside the project')
    try:
        prior=json.loads(record.read_text(encoding='utf-8'))
        if not isinstance(prior,dict) or prior.get('identity')!=synthesis_identity(config):return None
        if not encoded.is_file() or prior.get('sha256')!=digest(encoded):return None
        if provider in ('fish','elevenlabs') and (not prior.get('boundaries') or prior.get('boundaries_sha256')!=synthesis_identity(prior['boundaries'])):return None
        return prior
    except (OSError,ValueError,TypeError):
        return None


def resolve_timing(script):
    """Validate assembly-only pauses before any remote synthesis request.

    A pause is real silence in the narration track. The editor must provide
    separately reviewed original footage/audio for that window; this function
    neither invents speech nor claims a listening review.
    """
    mode=script.get('timing_mode','fixed')
    if mode not in ('fixed','natural'):raise ValueError('Unknown timing mode')
    pauses=script.get('pauses_after',[0]*len(script['clauses']))
    if not isinstance(pauses,list) or len(pauses)!=len(script['clauses']):
        raise ValueError('Pauses must have exactly one entry per narration clause')
    for pause in pauses:
        if isinstance(pause,bool) or not isinstance(pause,(int,float)) or not math.isfinite(pause) or not 0<=pause<=60:
            raise ValueError('Original-audio pause must be finite and 0..60 seconds')
        if pause and round(pause*30)<1:raise ValueError('Original-audio pause must occupy at least one video frame')
    if mode=='fixed' and any(pauses):raise ValueError('Original-audio pauses require natural timing mode')
    maximum=script.get('max_duration_seconds',180)
    end_hold=script.get('end_hold_seconds',.5)
    for value,name,lo,hi in ((maximum,'Maximum duration',5,480),(end_hold,'End hold',0,3)):
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not lo<=value<=hi:
            raise ValueError(f'{name} must be finite and {lo}..{hi} seconds')
    if sum(pauses)>maximum:raise ValueError('Requested pauses exceed maximum duration')
    titles=script.get('chapter_titles',[])
    if not isinstance(titles,list):raise ValueError('Chapter titles must be a list')
    seen=set()
    for title in titles:
        if not isinstance(title,dict):raise ValueError('Chapter title must be an object')
        index=title.get('before_clause');seconds=title.get('duration_seconds')
        if type(index) is not int or not 0<index<len(script['clauses']) or index in seen:
            raise ValueError('Chapter title needs a unique non-opening clause index')
        if type(seconds) not in (int,float) or not math.isfinite(seconds) or not 2<=seconds<=5:
            raise ValueError('Chapter title duration must be 2..5 seconds')
        if not isinstance(title.get('title'),str) or not title['title'].strip():raise ValueError('Chapter title text is required')
        seen.add(index)
    if titles and mode!='natural':raise ValueError('Chapter titles require natural timing')
    if sum(pauses)+sum(t['duration_seconds'] for t in titles)>maximum:raise ValueError('Editorial holds exceed maximum duration')
    return dict(mode=mode,pauses_after=pauses,max_duration_seconds=maximum,end_hold_seconds=end_hold,chapter_titles=titles)


def retiming_plan(script, raw_seconds):
    """Natural mode rewrites outliers rather than stretching or crushing speech."""
    if not math.isfinite(raw_seconds) or raw_seconds<=0:raise ValueError('Voice duration must be positive and finite')
    mode=script.get('timing_mode','fixed')
    if mode not in ('fixed','natural'):raise ValueError('Unknown timing mode')
    if mode=='natural':
        assembly=resolve_timing(script)
        total=math.ceil((.35+raw_seconds+assembly['end_hold_seconds'])*30-1e-8)/30
        if raw_seconds<5 or total>assembly['max_duration_seconds']:
            raise ValueError(f'Natural timeline must contain at least 5 seconds and finish within {assembly["max_duration_seconds"]} seconds; revise the narration or original-audio windows')
        return dict(target_seconds=raw_seconds,tempo_ratio=1.0,speech_seconds=raw_seconds,
                    tail_padding_seconds=0,total_duration_seconds=total,
                    end_hold_seconds=total-.35-raw_seconds)
    target=58.6
    if script.get('voice_provider') in ('fish','elevenlabs'):
        ratio=1.0
        if not 56<=raw_seconds<=target:
            raise ValueError(f'Narration at its selected playback speed is {raw_seconds:.3f}s; revise the narration to fit 56.0..{target:.1f}s')
    elif script.get('voice_profile')=='expressive_natural':
        ratio=max(1.0,raw_seconds/target)
        if raw_seconds<56 or ratio>1.03:
            action='expand the evidence-bound narration' if raw_seconds<56 else 'shorten the narration'
            raise ValueError(f'Script must be revised: natural delivery is {raw_seconds:.3f}s; expected 56.0..{target*1.03:.3f}s. {action}; no slowdown or more than 3% global speedup allowed')
    else:
        ratio=raw_seconds/target;minimum=script.get('minimum_tempo_ratio',.85)
        if not minimum<=ratio<=1.22:
            raise ValueError(f'Script must be revised: retiming ratio {ratio:.3f} outside {minimum}..1.22; energetic mode never slows voice to fill time')
    return dict(target_seconds=target,tempo_ratio=ratio,speech_seconds=raw_seconds/ratio,
                tail_padding_seconds=max(0,target-raw_seconds/ratio),total_duration_seconds=60.0)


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


def write_audio(path, audio):
    fd, temporary=tempfile.mkstemp(prefix='.voice-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(audio)
        os.replace(temporary,path)
    finally:
        Path(temporary).unlink(missing_ok=True)



def _complete_alignment_failure(exc, config):
    """Conservative eligibility, not a repair of rejected timestamps."""
    d = exc.diagnostic
    if exc.category != 'alignment' or not isinstance(d, dict):
        return False
    if (d.get('schema') != 'fish-alignment-failure/v1' or
            d.get('category') != 'alignment' or d.get('narration_text') != config['text'] or
            d.get('latest_snapshot_per_chunk') is not True):
        return False
    def finite(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    duration = d.get('audio_duration_seconds')
    if not finite(duration) or duration <= 0 or not isinstance(d.get('audio_bytes'), int) or d['audio_bytes'] <= 44:
        return False
    if not re.fullmatch(r'[0-9a-f]{64}', str(d.get('audio_sha256', ''))):
        return False
    chunks = d.get('chunks')
    sequences = d.get('received_chunk_sequences')
    if not isinstance(chunks, list) or not chunks or sequences != list(range(len(chunks))):
        return False
    end = 0.0
    for index, chunk in enumerate(chunks):
        if not isinstance(chunk, dict) or chunk.get('chunk_seq') != index:
            return False
        offset, length = chunk.get('chunk_audio_offset_sec'), chunk.get('audio_duration')
        segments = chunk.get('segments')
        if not finite(offset) or not finite(length) or length <= 0 or abs(offset-end) > .05:
            return False
        if not isinstance(segments, list) or not segments:
            return False
        for segment in segments:
            if not isinstance(segment, dict) or not isinstance(segment.get('text'), str):
                return False
            if not finite(segment.get('start')) or not finite(segment.get('end')):
                return False
        end = offset + length
    return abs(end-duration) <= .05


async def _fish_clause(config, out, index, *, retry_alignment=True):
    """One extra known-invalid free response, durably bounded per clause/config.

    This does not certify service stability or zero provider resource consumption.
    An interrupted retry is not automatically resumed. Caller must inspect it.
    Existing valid caches bypass this function. No changes to timing validation.
    """
    identity = synthesis_identity(config)
    marker = out / f'{index:03}-fish-alignment-retry-{identity}.json'
    if retry_alignment and marker.exists():
        raise fish_voice.FishVoiceError('alignment', f'Clause {index+1}: alignment retry budget already reserved; inspect prior outcome')
    for attempt in range(2 if retry_alignment else 1):
        try:
            return await asyncio.to_thread(fish_voice.synthesize, config)
        except fish_voice.FishVoiceError as exc:
            diagnostic = exc.diagnostic
            persisted = False
            if diagnostic is not None:
                diagnostic.update(clause_index=index, clause_number=index+1, synthesis_identity=identity)
                try:
                    fd, name = tempfile.mkstemp(prefix=f'{index:03}-fish-alignment-failure-', suffix='.json', dir=out)
                    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                        json.dump(diagnostic, stream, ensure_ascii=False, indent=2, allow_nan=False)
                        stream.flush(); os.fsync(stream.fileno())
                    persisted = True
                except (OSError, ValueError):
                    pass
            if attempt == 0 and retry_alignment and persisted and _complete_alignment_failure(exc, config):
                try:
                    # Reserve before any second request; crash/unknown outcome cannot reset it.
                    with marker.open('x', encoding='utf-8') as stream:
                        json.dump({'schema':'fish-alignment-retry/v1', 'synthesis_identity':identity,
                                   'clause_index':index, 'max_extra_attempts':1,
                                   'failure_evidence':Path(name).name}, stream)
                        stream.flush(); os.fsync(stream.fileno())
                except OSError:
                    raise fish_voice.FishVoiceError('alignment', f'Clause {index+1}: cannot reserve alignment retry; inspect prior outcome') from None
                continue
            suffix = ' (could not persist alignment evidence)' if diagnostic is not None and not persisted else ''
            raise fish_voice.FishVoiceError(exc.category, f'Clause {index+1}: {exc.detail}'+suffix,
                                           retryable=exc.retryable, retry_after=exc.retry_after,
                                           diagnostic=diagnostic) from None


async def prepare(project, *, allow_free_online=False, retry_complete_alignment=True):
    project=Path(project).resolve(); script=json.loads((project/'script.json').read_text(encoding='utf-8'))
    eleven=script.get('voice_provider')=='elevenlabs'
    if not allow_free_online and not eleven:
        raise ValueError('This voice route requires explicit free-online selection')
    delivery=resolve_prosody(script);assembly=resolve_timing(script)
    fish=script.get('voice_provider')=='fish'
    configs=[synthesis_config(script,text,prosody) for text,prosody in zip(script['clauses'],delivery)]
    if not (fish or eleven):
        import edge_tts
    out=project/'voice';out.mkdir(exist_ok=True)
    chunks=[];clauses=[];pause_windows=[];title_windows=[];position=0;title_alignment=0
    titles={t['before_clause']:t for t in assembly['chapter_titles']}
    for index,config in enumerate(configs):
        if index in titles:
            title=titles[index];start_frame=math.ceil((.35+position)*30-1e-8)
            alignment_samples=max(0,start_frame*1600-round((.35+position)*48000))
            frames=round(title['duration_seconds']*30)
            chunks.append(np.zeros(alignment_samples+frames*1600,dtype=np.float32))
            position+=(alignment_samples+frames*1600)/48000
            title_alignment+=alignment_samples/48000
            title_windows.append({**title,'start_frame':start_frame,'end_frame':start_frame+frames,
                                  'start':start_frame/30,'end':(start_frame+frames)/30})
        text=config['text'];prosody=delivery[index]
        identity=synthesis_identity(config)
        provider=config['provider']
        encoded=out/(f'{index:03}-{provider}.wav' if fish or eleven else f'{index:03}.mp3')
        wav=out/f'{index:03}.wav';record=out/f'{index:03}.json'
        prior=cached_synthesis(project,index,config)
        if prior is None:
            if fish:
                audio,boundaries=await _fish_clause(config,out,index,
                                                    retry_alignment=retry_complete_alignment)
                write_audio(encoded,audio)
            elif eleven:
                from .channel_voice import synthesize
                boundaries=await asyncio.to_thread(synthesize,config,encoded)
            else:
                stream=edge_tts.Communicate(text,voice=config['voice'],rate=config['rate'],pitch=config['pitch'],boundary='WordBoundary')
                boundaries=[]
                with encoded.open('wb') as f:
                    async for chunk in stream.stream():
                        if chunk['type']=='audio':f.write(chunk['data'])
                        elif chunk['type']=='WordBoundary':boundaries.append(chunk)
            prior={'identity':identity,'config':config,'sha256':digest(encoded),'boundaries':boundaries}
            if fish or eleven:
                prior['boundaries_sha256']=synthesis_identity(boundaries)
            write_json(record,prior)
        command(['ffmpeg','-v','error','-y','-i',encoded,'-ac','1','-ar','48000','-c:a','pcm_s16le',wav])
        samples=read_wav(wav)
        envelope=np.array([np.sqrt(np.mean(samples[i:i+480]**2)) for i in range(0,len(samples),480)])
        if not len(envelope):raise ValueError('TTS returned empty audio')
        active=np.where(envelope>max(.002,float(envelope.max())*.018))[0]
        if not len(active):raise ValueError('TTS returned silence')
        natural=fish or eleven or script.get('voice_profile')=='expressive_natural'
        trim_start=0
        # V4 timestamps align pictures and subtitles. Quiet consonants and
        # releases can extend beyond them, so assemble the intact PCM take.
        if not eleven:
            trim_start=max(0,(int(active[0])-(6 if natural else 4))*480)
            trim_end=(int(active[-1])+(9 if natural else 6))*480
            if fish:
                first,last=prior['boundaries'][0],prior['boundaries'][-1]
                trim_start=min(trim_start,math.floor(first['offset']*48000/1e7))
                trim_end=max(trim_end,math.ceil((last['offset']+last['duration'])*48000/1e7))
            samples=samples[trim_start:min(len(samples),trim_end)]
        length=len(samples)/48000
        words=[];cursor=0
        for word in prior['boundaries']:
            at=word['char_start'] if fish else text.find(word['text'],cursor)
            if at<cursor or text[at:at+len(word['text'])]!=word['text']:
                raise ValueError('TTS word metadata does not match script')
            cursor=at+len(word['text'])
            word_start=max(0,word['offset']/1e7-trim_start/48000)
            word_end=min(length,(word['offset']+word['duration'])/1e7-trim_start/48000)
            if fish and word_end<=word_start:
                raise fish_voice.FishVoiceError('alignment','Timestamp falls outside the assembled audio')
            words.append({'text':word['text'],'char_start':at,'char_end':cursor,
                          'raw_start':position+word_start,'raw_end':position+word_end})
        gap=prosody['gap_seconds']
        if (natural or assembly['mode']=='natural') and index==len(script['clauses'])-1:gap=0
        if assembly['mode']=='natural':gap=round(gap*48000)/48000
        requested_pause=assembly['pauses_after'][index]
        pause_frames=round(requested_pause*30)
        pause=pause_frames/30
        clauses.append({'index':index,'text':text,'raw_start':position,'raw_end':position+length,'raw_seconds':length,'words':words,
                        'delivery':dict(prosody),'applied_gap_seconds':gap,'inserted_pause_seconds':pause,'alignment_gap_seconds':0,'synthesis_identity':identity})
        chunks.extend([samples,np.zeros(round(gap*48000),dtype=np.float32)]);position+=length+gap
        if pause:
            start_frame=math.ceil((.35+position)*30-1e-8)
            alignment_samples=max(0,start_frame*1600-round((.35+position)*48000))
            alignment=alignment_samples/48000
            chunks.append(np.zeros(alignment_samples,dtype=np.float32));position+=alignment
            clauses[-1]['alignment_gap_seconds']=alignment
            pause_windows.append(dict(clause_index=index,raw_start=start_frame/30-.35,
                                     raw_end=(start_frame+pause_frames)/30-.35,duration=pause,
                                     requested_duration=requested_pause,start_frame=start_frame,end_frame=start_frame+pause_frames))
            chunks.append(np.zeros(pause_frames*1600,dtype=np.float32));position+=pause
        print(f'voice {index+1}/{len(script["clauses"])}: {length:.2f}s',flush=True)
    raw=out/'narration-raw.wav';write_wav(raw,np.concatenate(chunks))
    voice_info=(dict(provider='fish',model=configs[0]['model'],voice=configs[0]['voice'],rate=1.0) if fish else
                dict(provider='edge-tts free online',voice=script.get('voice'),
                     rate='per-clause' if script.get('voice_profile')=='expressive_natural' else script.get('rate')))
    if eleven:
        voice_info=dict(provider='elevenlabs',model=configs[0]['model'],voice=configs[0]['voice'],rate=configs[0]['tempo'])
    write_json(out/'delivery-review.json',dict(voice_profile=script.get('voice_profile','legacy'),timing_mode=assembly['mode'],raw_seconds=position,
        clauses=[{k:c[k] for k in ('index','raw_seconds','delivery','applied_gap_seconds','inserted_pause_seconds','alignment_gap_seconds')} for c in clauses],
        pause_windows=pause_windows,**voice_info,
        subjective_listening_verified=False))
    retiming=retiming_plan(script,position);target=retiming['target_seconds'];ratio=retiming['tempo_ratio']
    final=out/'narration.wav'
    if assembly['mode']=='natural':
        # Preserve exact PCM boundaries and genuinely silent original-audio
        # windows; even atempo=1 need not be applied to an unretimed track.
        shutil.copyfile(raw,final)
    elif fish or eleven:
        padding=np.zeros(round(retiming['tail_padding_seconds']*48000),dtype=np.float32)
        write_wav(final,np.concatenate([*chunks,padding]))
    else:
        command(['ffmpeg','-v','error','-y','-i',raw,'-af',f'atempo={ratio:.9f},apad,atrim=duration={target}','-ac','1','-ar','48000',final])
    for clause in clauses:
        clause['start']=.35+clause['raw_start']/ratio
        clause['end']=.35+clause['raw_end']/ratio
        for word in clause['words']:
            word['start']=.35+word['raw_start']/ratio
            word['end']=.35+word['raw_end']/ratio
    for window in pause_windows:
        window.update(start=.35+window['raw_start']/ratio,end=.35+window['raw_end']/ratio,duration=window['duration']/ratio)
    report={**voice_info,'raw_seconds':position,
            'voice_profile':script.get('voice_profile','legacy'),'retiming':retiming,'timing_mode':assembly['mode'],
            'tempo_ratio':ratio,'target_speech_seconds':target,'start_offset':.35,'clauses':clauses,
            'raw_speech_seconds':sum(c['raw_seconds'] for c in clauses),
            'regular_gap_seconds':sum(c['applied_gap_seconds'] for c in clauses),
            'alignment_gap_seconds':sum(c['alignment_gap_seconds'] for c in clauses),
            'inserted_pause_seconds':sum(w['duration'] for w in pause_windows),
            'pause_windows':pause_windows,'chapter_title_windows':title_windows,
            'chapter_title_seconds':sum(t['end']-t['start'] for t in title_windows),
            'chapter_alignment_gap_seconds':title_alignment,
            'speech_windows':[dict(clause_index=c['index'],start=c['start'],end=c['end']) for c in clauses],
            'total_duration_seconds':retiming['total_duration_seconds'],
            'timing_method':('ElevenLabs alignment for captions and picture cuts; complete decoded takes are assembled with their pauses.' if eleven else
                             'Fish Audio alignment from the same synthesis stream, adjusted for measured silence trim and assembly. '
                             'Contiguous segments with zero duration may share a measured group. Listening is required to verify the spoken text.' if fish else
                             'TTS WordBoundary metadata, adjusted for measured silence trim and global tempo; not human listening or independent forced alignment'),
            'subjective_listening_verified':False,'sha256':digest(final)}
    write_json(out/'timing.json',report)
    return report


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('project');p.add_argument('--free-online',action='store_true');a=p.parse_args()
    print(json.dumps(asyncio.run(prepare(a.project,allow_free_online=a.free_online)),ensure_ascii=True))
