"""Offline pause auditions: insert silence without resynthesizing approved speech.

Produces a separate audition, not an automatically approved video input.
Anchor positions use the existing measured alignment; listening is still required.
"""
import argparse
import json
import math
from pathlib import Path
import subprocess
import wave

import numpy as np

from .download_support import digest, write_json


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def locate_pauses(timing, plan, samples, rate):
    if not isinstance(plan, list) or not plan:
        raise ValueError('Provide a nonempty pause plan')
    points = []
    clauses = timing['clauses']
    for entry in plan:
        index, seconds = entry.get('clause_index'), entry.get('extra_seconds')
        if type(index) is not int or not 0 <= index < len(clauses):
            raise ValueError('Invalid clause index')
        if type(seconds) not in (int, float) or not math.isfinite(seconds) or not .1 <= seconds <= 2:
            raise ValueError('Extra pause must be 0.1..2 seconds')
        clause = clauses[index]
        anchor = entry.get('after_text')
        if anchor is not None:
            if not isinstance(anchor, str) or not anchor or clause['text'].count(anchor) != 1:
                raise ValueError('Text anchor must occur exactly once in its clause')
            end = clause['text'].index(anchor) + len(anchor)
            words = clause['words']
            if any(w['char_start'] < end < w['char_end'] for w in words):
                raise ValueError('Anchor splits a measured word group')
            before = [w for w in words if w['char_end'] <= end]
            after = [w for w in words if w['char_start'] >= end]
            if not before or not after:
                raise ValueError('Internal anchor needs speech on both sides; use clause pause at end')
            left, right = before[-1]['raw_end'], after[0]['raw_start']
        else:
            if index == len(clauses)-1:
                raise ValueError('No trailing silence padding in a pause audition')
            left, right = clause['raw_end'], clauses[index+1]['raw_start']
        if right - left < .04:
            raise ValueError('No measured speech gap for this anchor')
        # Pick a low-amplitude point inside the measured gap, away from speech.
        lo = max(1, math.ceil((left+.01)*rate))
        hi = min(len(samples)-1, math.floor((right-.01)*rate))
        if hi <= lo:
            raise ValueError('Invalid measured gap')
        pos = lo + int(np.argmin(np.abs(samples[lo:hi].astype(np.int32))))
        if max(abs(int(samples[pos-1])), abs(int(samples[pos]))) > 500:
            raise ValueError('No quiet insertion boundary; review anchor')
        points.append(dict(entry, input_sample=pos, extra_samples=round(seconds*rate)))
    points.sort(key=lambda p:p['input_sample'])
    if len({p['input_sample'] for p in points}) != len(points):
        raise ValueError('Duplicate pause boundary')
    return points


def insert_silence(samples, points):
    chunks, cursor, added = [], 0, 0
    for point in points:
        pos, size = point['input_sample'], point['extra_samples']
        if not cursor <= pos <= len(samples) or size <= 0:
            raise ValueError('Invalid or unordered insertion')
        chunks.extend((samples[cursor:pos], np.zeros(size, dtype=samples.dtype)))
        point['output_start_sample'] = pos + added
        point['output_end_sample'] = pos + added + size
        cursor, added = pos, added + size
    chunks.append(samples[cursor:])
    return np.concatenate(chunks)


def revise(source, destination, plan_path):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if destination.exists() or destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError('Use a new destination outside the source project')
    original = source/'voice/narration.wav'
    delivery, timing = read(source/'research/delivery.json'), read(source/'voice/timing.json')
    if delivery['wav_sha256'] != digest(original) or timing['sha256'] != digest(original):
        raise ValueError('Source audio hash changed')
    if any(digest(source/name) != sha for name,sha in delivery['inputs'].items()):
        raise ValueError('Source editorial inputs changed')
    if timing['tempo_ratio'] != 1.0:
        raise ValueError('Pause audition requires an unretimed source')
    with wave.open(str(original),'rb') as f:
        if (f.getnchannels(), f.getsampwidth()) != (1,2):
            raise ValueError('Expected mono PCM16')
        rate = f.getframerate()
        samples = np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').copy()
    plan = read(plan_path)
    points = locate_pauses(timing, plan, samples, rate)
    edited = insert_silence(samples, points)
    # Removing inserted spans must recover every original PCM sample exactly.
    keep = np.ones(len(edited),dtype=bool)
    for p in points:
        keep[p['output_start_sample']:p['output_end_sample']] = False
    if not np.array_equal(edited[keep], samples):
        raise ValueError('Speech preservation check failed')
    destination.mkdir(parents=True)
    wav, mp3 = destination/'narration.wav', destination/'narration.mp3'
    with wave.open(str(wav),'wb') as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(rate)
        f.writeframes(edited.tobytes())
    subprocess.run(['ffmpeg','-v','error','-y','-i',str(wav),'-codec:a','libmp3lame','-q:a','2',str(mp3)],check=True,capture_output=True)
    subprocess.run(['ffmpeg','-v','error','-i',str(mp3),'-f','null','-'],check=True,capture_output=True)
    def shifted(t):
        sample = round(t*rate)
        return (sample+sum(p['extra_samples'] for p in points if p['input_sample'] <= sample))/rate
    aligned = []
    for c in timing['clauses']:
        aligned.append({'text':c['text'],'start':shifted(c['raw_start']),'end':shifted(c['raw_end']),
                        'words':[{'text':w['text'],'char_start':w['char_start'],'char_end':w['char_end'],
                                  'start':shifted(w['raw_start']),'end':shifted(w['raw_end'])} for w in c['words']]})
    write_json(destination/'timing.json',{'schema':'pause-audition/v1','time_origin':'audio file sample zero',
                                        'clauses':aligned,'seconds':len(edited)/rate})
    report = dict(status='awaiting_user_listening_review',source=str(source),source_wav_sha256=digest(original),
                  wav_sha256=digest(wav),mp3_sha256=digest(mp3),seconds=len(edited)/rate,
                  extra_seconds=(len(edited)-len(samples))/rate,tempo_ratio=1.0,tts_requests=0,
                  original_pcm_preserved=True,full_mp3_decode='passed',actual_listening_verified=False,
                  video_rendered=False,pauses=points,
                  scope='Separate pause audition; not automatically approved or promoted to video')
    write_json(destination/'delivery.json',report)
    write_json(destination/'pause-plan.json',plan)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source');parser.add_argument('destination');parser.add_argument('--plan',required=True)
    args=parser.parse_args()
    print(json.dumps(revise(args.source,args.destination,args.plan),ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
