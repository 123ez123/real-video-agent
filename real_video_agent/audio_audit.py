"""Reconstruct and audit editorial audio from current inputs, without listening claims."""
import hashlib
import json
import math
from pathlib import Path
import subprocess
import wave

import numpy as np

from .download_support import digest
from .source_audio import SAMPLE_RATE, _attenuate_window, _decode, original_windows

STEMS = ('source-bed.wav', 'narration-bed.wav', 'music-bed.wav', 'mix.wav')


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
        raise ValueError('Audio metadata requires finite numbers')
    return float(value)


def _pcm(path, count):
    with wave.open(str(path), 'rb') as stream:
        if (stream.getframerate(), stream.getnchannels(), stream.getsampwidth(), stream.getcomptype()) != (48000, 2, 2, 'NONE'):
            raise ValueError(f'Invalid PCM format: {path.name}')
        if stream.getnframes() != count:
            raise ValueError(f'Wrong PCM duration: {path.name}')
        raw = stream.readframes(count)
    if len(raw) != count*4:
        raise ValueError(f'Truncated PCM: {path.name}')
    return np.frombuffer(raw, dtype='<i2').reshape(-1, 2)


def _quantize(samples):
    return (np.clip(samples, -.999, .999)*32767).astype('<i2')


def audit_editorial_audio(project, out, timeline, duration):
    """Return ``{checks, details, passed}``; invalid/missing evidence fails closed.

    Rebuilds the current mix in memory, including normalization and ramps, so
    changing a report's flags or its hashes cannot approve a wrong audio stem.
    Does not modify files or audit final AAC, and never performs listening QA.
    """
    project, out = Path(project).resolve(), Path(out).resolve()
    checks = {name: False for name in ('audio_duration_bound', 'audio_windows_bound',
        'audio_sources_current', 'audio_stems_current', 'audio_pcm_format_and_length',
        'audio_original_reconstructed', 'audio_narration_reconstructed', 'audio_music_reconstructed',
        'audio_original_windows_silent', 'audio_mix_reconstructed', 'audio_inputs_stable')}
    details = {'subjective_listening_verified': False, 'final_encoded_audio_verified': False,
               'binding_method': 'reconstruction_from_current_inputs', 'windows': []}
    bindings = {}

    def bind(path):
        path = Path(path).resolve()
        bindings[str(path)] = digest(path)
        return bindings[str(path)]

    def require(condition, message):
        if not condition:
            raise ValueError(message)

    try:
        duration = _number(duration)
        require(0 < duration <= 600 and abs(duration*30-round(duration*30)) < 1e-6, 'Duration must be a positive 30 fps frame count')
        count = round(duration*SAMPLE_RATE)
        require(abs(_number(timeline['duration_seconds'])-duration) < 1e-7, 'Timeline duration differs from requested duration')
        sound_path = out/'source-audio.json'
        bind(sound_path)
        sound = json.loads(sound_path.read_text(encoding='utf-8'))
        require(abs(_number(sound['duration_seconds'])-duration) < 1e-7, 'Source-audio report has stale duration')
        require(sound['sample_rate'] == SAMPLE_RATE and sound['channels'] == 2, 'Source-audio report format differs')
        checks['audio_duration_bound'] = True
        details['duration_seconds'] = duration
        details['timeline_sha256'] = hashlib.sha256(json.dumps(timeline, sort_keys=True, ensure_ascii=False, allow_nan=False).encode('utf-8')).hexdigest()
        for shot in timeline['shots']:
            if shot.get('mode') not in ('immersive', 'quote'):
                continue
            if 'start_frame' in shot:
                frame = _number(shot['start_frame'])
                require(frame == round(frame) and abs(_number(shot.get('start',frame/30))-frame/30) < 1e-7, 'Original shot start differs from frame position')
                if 'end_frame' in shot:
                    end_frame = _number(shot['end_frame'])
                    require(end_frame == round(end_frame) and abs(_number(shot['duration'])-(end_frame-frame)/30) < 1e-7, 'Original shot duration differs from frame range')
        expected = original_windows(timeline['shots'], timeline['assets'], duration)
        reported = sound['windows']
        require(isinstance(reported, list) and len(expected) == len(reported), 'Missing or extra original window in report')
        for expected_window, actual_window in zip(expected, reported):
            for key in ('asset', 'mode', 'source_sha256', 'page_url', 'quote_evidence'):
                require(expected_window[key] == actual_window[key], f'Original window identity differs: {key}')
            for key in ('start', 'end', 'source_start', 'source_end'):
                require(abs(expected_window[key]-_number(actual_window[key])) < 1e-7, f'Original window range differs: {key}')
        require(abs(sum(w['end']-w['start'] for w in expected)-_number(sound['source_seconds'])) < 1e-7, 'Original window total differs from report')
        checks['audio_windows_bound'] = True
        details['original_audio_seconds'] = sum(w['end']-w['start'] for w in expected)
        for window in expected:
            asset = timeline['assets'][window['asset']]
            require(bind(asset['file']) == asset['sha256'], 'Original source bytes changed')
        checks['audio_sources_current'] = True
        require(set(sound['stems']) == set(STEMS), 'Report must bind all four known stems')
        for name in STEMS:
            require(bind(out/name) == sound['stems'][name], f'Stem hash differs: {name}')
        checks['audio_stems_current'] = True
        pcm = {name: _pcm(out/name, count) for name in STEMS}
        checks['audio_pcm_format_and_length'] = True
        original = np.zeros((count, 2), dtype=np.float32)
        ramp = round(.03*SAMPLE_RATE)
        for window, declared in zip(expected, reported):
            begin, end = round(window['start']*SAMPLE_RATE), round(window['end']*SAMPLE_RATE)
            require(end > begin, 'Original window is shorter than one audio sample')
            decoded = _decode(timeline['assets'][window['asset']]['file'], start=window['source_start'], duration=(end-begin)/SAMPLE_RATE)
            require(len(decoded) >= end-begin-round(.04*SAMPLE_RATE), 'Source audio ended before reviewed window')
            if len(decoded) < end-begin:
                decoded = np.pad(decoded, ((0,end-begin-len(decoded)),(0,0)))
            decoded = decoded[:end-begin]
            peak = float(np.abs(decoded).max())
            rms = float(np.sqrt(np.mean(decoded.astype(float)**2)))
            require(peak >= .0001, 'Original source is digitally silent')
            gain = min(1.0, .70/peak)
            edge = min(ramp, len(decoded)//2)
            for key, calculated in (('applied_gain',gain), ('edge_ramp_seconds',edge/SAMPLE_RATE), ('input_peak',peak), ('input_rms',rms)):
                require(abs(_number(declared[key])-calculated) < 1e-6, f'Original source signal metadata differs: {key}')
            decoded *= gain
            decoded[:edge] *= np.linspace(0,1,edge,dtype=np.float32)[:,None]
            decoded[-edge:] *= np.linspace(1,0,edge,dtype=np.float32)[:,None]
            original[begin:end] = decoded
            voice_nonzero = int(np.count_nonzero(pcm['narration-bed.wav'][begin:end]))
            music_nonzero = int(np.count_nonzero(pcm['music-bed.wav'][begin:end]))
            require(voice_nonzero == music_nonzero == 0, 'Actual narration or music is not silent in original window')
            require(_number(declared['narration_peak']) == _number(declared['added_music_peak']) == 0, 'Window silence metadata differs')
            details['windows'].append(dict(asset=window['asset'], start=window['start'], end=window['end'],
                source_sha256=window['source_sha256'], narration_nonzero_samples=voice_nonzero, music_nonzero_samples=music_nonzero))
        require(sound['narration_silent_in_original_windows'] is True and sound['music_silent_in_original_windows'] is True, 'Report silence flags disagree with actual windows')
        checks['audio_original_windows_silent'] = True
        require(np.array_equal(_quantize(original), pcm['source-bed.wav']), 'Original PCM differs from current source reconstruction')
        checks['audio_original_reconstructed'] = True
        timing_path = project/'voice/timing.json'
        bind(timing_path)
        timing = json.loads(timing_path.read_text(encoding='utf-8'))
        require(isinstance(timing.get('clauses'),list) and bool(timing['clauses']), 'Narration timing requires clauses')
        previous = 0.0
        for clause in timing['clauses']:
            start, end = _number(clause['start']), _number(clause['end'])
            require(0 <= start < end <= duration+.001 and start >= previous-.001, 'Narration clause times are invalid')
            previous = end
        bind(project/'voice/narration.wav')
        narration = np.zeros_like(original)
        spoken = _decode(project/'voice/narration.wav', audio_filter='loudnorm=I=-16:TP=-2:LRA=7')
        offset = round(_number(timing.get('start_offset', .35))*SAMPLE_RATE)
        require(0 <= offset < count and len(spoken)+offset <= count+round(.04*SAMPLE_RATE), 'Narration length/offset differs from episode')
        length = min(len(spoken),count-offset)
        narration[offset:offset+length] = spoken[:length]
        music = np.zeros_like(original)
        music_path = out/'music-original.wav'
        details['music_input_present'] = music_path.exists()
        if music_path.exists():
            bind(music_path)
            bed = _decode(music_path)
            music[:min(len(bed),count)] = bed[:count]
        for window in expected:
            for clause in timing.get('clauses', []):
                start, end = _number(clause['start']), _number(clause['end'])
                require(max(start,window['start']) >= min(end,window['end'])-.001, 'Narration clause overlaps original window')
            begin, end = round(window['start']*SAMPLE_RATE),round(window['end']*SAMPLE_RATE)
            _attenuate_window(narration,begin,end,ramp)
            _attenuate_window(music,begin,end,ramp)
        require(np.array_equal(_quantize(narration),pcm['narration-bed.wav']), 'Narration PCM differs from current input/timing')
        checks['audio_narration_reconstructed'] = True
        require(np.array_equal(_quantize(music),pcm['music-bed.wav']), 'Music PCM differs from current input')
        checks['audio_music_reconstructed'] = True
        mixed = original+narration+music
        gain = min(1.0,.89/max(float(np.abs(mixed).max()),1e-12))
        require(abs(_number(sound['mix_gain'])-gain) < 1e-7, 'Mix gain differs from reconstructed gain')
        mixed *= gain
        require(np.array_equal(_quantize(mixed),pcm['mix.wav']), 'Mix PCM differs from reconstructed tracks')
        checks['audio_mix_reconstructed'] = True
        require(all(digest(path)==sha for path,sha in bindings.items()), 'Audio inputs changed during audit')
        require(music_path.exists() == details['music_input_present'], 'Music input presence changed during audit')
        checks['audio_inputs_stable'] = True
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, EOFError, wave.Error, subprocess.TimeoutExpired) as exc:
        details['error'] = f'{type(exc).__name__}: {exc}'
    details['input_sha256'] = bindings
    return {'checks': checks, 'details': details, 'passed': all(checks.values())}
