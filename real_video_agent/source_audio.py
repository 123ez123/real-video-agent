"""Source-bound original sound and narration-free editorial windows.

The checks here are timing, identity and signal checks. They do not establish
that a speaker finished a thought or that a mix sounds good to a listener.
"""
import json
import math
from pathlib import Path
import subprocess
import wave

import numpy as np

from .download_support import digest, write_json

SAMPLE_RATE = 48000
ORIGINAL_MODES = ('immersive', 'quote', 'silent_demo')
SILENT_PEAK_LIMIT = 1e-6
SILENT_LABEL = '官方无声演示 · 观察动作'


def _finite(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f'{name} must be finite')
    return float(value)


def reviewed_source_duration(shot):
    """A whole reviewed quote may end inside its final output video frame."""
    length=_finite(shot['duration'],'Window duration')
    if 'source_duration' not in shot:return length
    source_length=_finite(shot['source_duration'],'Reviewed source duration')
    evidence=shot.get('quote_evidence') or {}
    if (shot.get('mode')!='quote' or not isinstance(evidence,dict) or source_length<=0
            or source_length>length or abs(length*30-round(length*30))>1e-7
            or math.ceil(source_length*30-1e-7)!=round(length*30)):
        raise ValueError('Quote was cut before or after its reviewed complete passage; only the ceil frame may hold')
    start=_finite(shot['source_start'],'Source start')
    if (abs(_finite(evidence.get('source_start'),'Quote boundary')-start)>1e-7
            or abs(_finite(evidence.get('source_end'),'Quote boundary')-(start+source_length))>1e-7):
        raise ValueError('Quote source duration differs from reviewed complete passage')
    return source_length


def _run(args):
    result = subprocess.run([str(a) for a in args], capture_output=True, timeout=300)
    if result.returncode:
        raise RuntimeError(result.stderr.decode('utf-8', 'replace')[-3000:])
    return result


def _decode(path, *, start=None, duration=None, audio_filter=None):
    args = ['ffmpeg', '-v', 'error', '-nostdin']
    if start is not None: args += ['-ss', start]
    args += ['-i', path]
    if duration is not None: args += ['-t', duration]
    args += ['-map', '0:a:0', '-vn']
    if audio_filter: args += ['-af', audio_filter]
    args += ['-ac', '2', '-ar', SAMPLE_RATE, '-f', 'f32le', '-']
    raw = _run(args).stdout
    samples = np.frombuffer(raw, dtype='<f4')
    if not len(samples) or len(samples) % 2 or not np.isfinite(samples).all():
        raise ValueError('Decoded audio is empty, incomplete or non-finite')
    return samples.reshape(-1, 2).copy()


def _write_stereo(path, samples):
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(2); stream.setsampwidth(2); stream.setframerate(SAMPLE_RATE)
        stream.writeframes((np.clip(samples, -.999, .999) * 32767).astype('<i2').tobytes())


def _probe_audio(path, *, allow_missing=False):
    probe = json.loads(_run(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', path]).stdout)
    present = any(s.get('codec_type') == 'audio' for s in probe['streams'])
    if not present and not allow_missing:
        raise ValueError('Original sound requested but source has no audio stream')
    return present


def _window_audio(path, window, count):
    """Measure actual source PCM; silent demos never substitute for source sound."""
    silent = window['mode'] == 'silent_demo'
    present = _probe_audio(path, allow_missing=silent)
    source_count=round((window['source_end']-window['source_start'])*SAMPLE_RATE)
    if not 0<source_count<=count:raise ValueError('Source PCM duration exceeds its timeline window')
    audio = (_decode(path, start=window['source_start'], duration=source_count/SAMPLE_RATE)
             if present else np.zeros((source_count, 2), dtype=np.float32))
    if len(audio) < source_count-round(.04*SAMPLE_RATE):
        raise ValueError('Original audio decoded shorter than its reviewed passage')
    if len(audio) < source_count: audio = np.pad(audio, ((0,source_count-len(audio)),(0,0)))
    audio = audio[:source_count]
    peak = float(np.abs(audio).max()); rms = float(np.sqrt(np.mean(audio.astype(float)**2)))
    if silent:
        if peak > SILENT_PEAK_LIMIT:
            raise ValueError('silent_demo source PCM is not near silent')
        if abs(peak-window['silent_evidence']['measured_audio_peak']) > 1e-9:
            raise ValueError('silent_demo measured audio peak differs from actual source PCM')
        return np.zeros_like(audio), peak, rms, 0.0, 0
    if peak < .0001: raise ValueError('Original sound window is digitally silent')
    gain = min(1.0, .70/max(peak, 1e-12))
    edge = min(round(.03*SAMPLE_RATE), len(audio)//2)
    audio *= gain
    if edge:
        audio[:edge] *= np.linspace(0,1,edge,dtype=np.float32)[:,None]
        audio[-edge:] *= np.linspace(1,0,edge,dtype=np.float32)[:,None]
    if source_count<count:audio=np.pad(audio,((0,count-source_count),(0,0)))
    return audio, peak, rms, gain, edge


def original_windows(shots, assets, duration):
    """Resolve continuous original-sound passages, preserving whole quotations."""
    duration = _finite(duration, 'Episode duration')
    if not 0 < duration <= 600: raise ValueError('Audio duration must be within 0..600 seconds')
    windows = []
    for shot in shots:
        mode = shot.get('mode')
        if mode not in ORIGINAL_MODES: continue
        if shot.get('kind') != 'video' or shot.get('asset') not in assets:
            raise ValueError('Original sound needs a source-bound video shot')
        asset = assets[shot['asset']]
        start = _finite(shot.get('start', shot.get('start_frame', 0) / 30), 'Window start')
        length = _finite(shot['duration'], 'Window duration')
        source_length=reviewed_source_duration(shot)
        source_start = _finite(shot['source_start'], 'Source start')
        if start < 0 or length <= 0 or start + length > duration + .001:
            raise ValueError('Original sound window is outside the episode')
        if source_start < 0 or source_start + source_length > asset['duration_seconds'] + .001:
            raise ValueError('Original sound range exceeds verified source')
        row = dict(mode=mode, asset=shot['asset'], start=start, end=start+length,
                   source_start=source_start, source_end=source_start+source_length,
                   source_sha256=asset['sha256'], page_url=asset.get('page_url'),
                   quote_evidence=shot.get('quote_evidence'), silent_evidence=shot.get('silent_evidence'))
        if mode == 'silent_demo' and shot.get('footage_label') not in (SILENT_LABEL, SILENT_LABEL+' · 局部裁切'):
            raise ValueError('silent_demo requires the explicit official silent demonstration label')
        if windows and row['start'] < windows[-1]['end']-.001:
            raise ValueError('Original sound windows overlap or are unordered')
        if windows and all((windows[-1]['asset'] == row['asset'], windows[-1]['mode'] == mode,
                            abs((windows[-1]['end']-windows[-1]['start'])-(windows[-1]['source_end']-windows[-1]['source_start']))<1e-7,
                            abs(windows[-1]['end']-start) < .001,
                            abs(windows[-1]['source_end']-source_start) < .001,
                            windows[-1]['quote_evidence'] == row['quote_evidence'],
                            windows[-1]['silent_evidence'] == row['silent_evidence'])):
            windows[-1].update(end=row['end'], source_end=row['source_end'])
        else: windows.append(row)
    for row in windows:
        if row['mode'] == 'silent_demo':
            evidence = row['silent_evidence']
            if not isinstance(evidence, dict) or not isinstance(evidence.get('review_note'), str) or not evidence['review_note'].strip():
                raise ValueError('silent_demo requires explicit silent_evidence and review_note')
            if evidence.get('source_sha256') != row['source_sha256']:
                raise ValueError('silent_demo evidence differs from source identity')
            for key in ('source_start', 'source_end'):
                if abs(_finite(evidence.get(key), 'Silent boundary')-row[key]) > .001:
                    raise ValueError('silent_demo range differs from reviewed silent interval')
            peak = _finite(evidence.get('measured_audio_peak'), 'Measured silent PCM peak')
            if not 0 <= peak <= SILENT_PEAK_LIMIT:
                raise ValueError('silent_demo evidence must measure near-silent source PCM')
        if row['mode'] != 'quote': continue
        evidence = row['quote_evidence'] or {}
        if not isinstance(evidence, dict): raise ValueError('Quote needs reviewed transcript evidence')
        required = ('transcript', 'review_method', 'review_note', 'speaker', 'source_url')
        if any(not isinstance(evidence.get(k), str) or not evidence[k].strip() for k in required):
            raise ValueError('Quote needs source, speaker, transcript and boundary review notes')
        if evidence.get('source_sha256') != row['source_sha256'] or evidence.get('source_url') != row['page_url']:
            raise ValueError('Quote transcript identity differs from source')
        if evidence.get('boundaries_reviewed') is not True:
            raise ValueError('Quote requires explicit complete-sentence boundary review')
        if evidence['review_method'] not in ('original_caption_and_visual_context', 'human_listening'):
            raise ValueError('ASR alone cannot approve quotation boundaries')
        for key in ('source_start', 'source_end'):
            if abs(_finite(evidence.get(key), 'Quote boundary')-row[key]) > .001:
                raise ValueError('Quote was cut before or after its reviewed complete passage')
    return windows


def _attenuate_window(track, begin, end, ramp):
    """Mute the exact window with short fades entirely outside it."""
    before = min(ramp, begin); after = min(ramp, len(track)-end)
    if before: track[begin-before:begin] *= np.linspace(1, 0, before, dtype=np.float32)[:, None]
    track[begin:end] = 0
    if after: track[end:end+after] *= np.linspace(0, 1, after, dtype=np.float32)[:, None]


def mix_editorial_audio(project, out, timing, shots, assets, duration):
    """Write original, narration, music stems and the bounded stereo mix.

    `narration.wav` excludes its timing.start_offset but includes explicit pause
    samples. All shot start/end positions and clause timestamps are absolute.
    """
    project = Path(project).resolve(); out = Path(out).resolve(); out.mkdir(parents=True, exist_ok=True)
    windows = original_windows(shots, assets, duration)
    for window in windows:
        for clause in timing.get('clauses', []):
            if max(clause['start'], window['start']) < min(clause['end'], window['end'])-.001:
                raise ValueError('Narration overlaps original sound; revise timing instead of cutting words')
    count = round(duration*SAMPLE_RATE); ramp = round(.03*SAMPLE_RATE)
    original = np.zeros((count, 2), dtype=np.float32)
    for window in windows:
        asset = assets[window['asset']]; path = Path(asset['file'])
        if digest(path) != window['source_sha256']: raise ValueError('Original sound source changed after review')
        begin = round(window['start']*SAMPLE_RATE); end = round(window['end']*SAMPLE_RATE)
        audio, peak, rms, gain, edge = _window_audio(path, window, end-begin)
        original[begin:end] = audio
        window.update(input_peak=peak, input_rms=rms, applied_gain=gain, edge_ramp_seconds=edge/SAMPLE_RATE,
                      subjective_listening_verified=False)
    narration = np.zeros_like(original)
    spoken = _decode(project/'voice/narration.wav', audio_filter='loudnorm=I=-16:TP=-2:LRA=7')
    offset = round(_finite(timing.get('start_offset', .35), 'Narration offset')*SAMPLE_RATE)
    if offset < 0 or offset >= count: raise ValueError('Narration offset outside film')
    if len(spoken)+offset > count+round(.04*SAMPLE_RATE):
        raise ValueError('Narration extends beyond film; do not truncate final words')
    length = min(len(spoken),count-offset); narration[offset:offset+length] = spoken[:length]
    music = np.zeros_like(original); music_path = out/'music-original.wav'
    if music_path.exists():
        bed = _decode(music_path); length = min(len(bed),count); music[:length] = bed[:length]
    for window in windows:
        begin = round(window['start']*SAMPLE_RATE); end = round(window['end']*SAMPLE_RATE)
        _attenuate_window(narration, begin, end, ramp)
        _attenuate_window(music, begin, end, ramp)
        window.update(narration_peak=float(np.abs(narration[begin:end]).max()),
                      added_music_peak=float(np.abs(music[begin:end]).max()))
    mixed = original+narration+music
    mixed_peak = float(np.abs(mixed).max()); mix_gain = min(1.0,.89/max(mixed_peak,1e-12))
    mixed *= mix_gain
    for name, samples in [('source-bed.wav',original),('narration-bed.wav',narration),('music-bed.wav',music),('mix.wav',mixed)]:
        _write_stereo(out/name,samples)
    report = dict(duration_seconds=count/SAMPLE_RATE,sample_rate=SAMPLE_RATE,channels=2,windows=windows,
                  source_seconds=sum(w['source_end']-w['source_start'] for w in windows),mix_gain=mix_gain,
                  original_sound_seconds=sum(w['source_end']-w['source_start'] for w in windows if w['mode']!='silent_demo'),
                  silent_demo_seconds=sum(w['end']-w['start'] for w in windows if w['mode']=='silent_demo'),
                  stems={name:digest(out/name) for name in ('source-bed.wav','narration-bed.wav','music-bed.wav','mix.wav')},
                  narration_silent_in_original_windows=all(w['narration_peak']==0 for w in windows),
                  music_silent_in_original_windows=all(w['added_music_peak']==0 for w in windows),
                  subjective_listening_verified=False,
                  limits=['Boundary approval is supplied evidence, not automated speech comprehension',
                          'Signal and timing checks do not replace actual listening'])
    write_json(out/'source-audio.json',report)
    return report
