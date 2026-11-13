"""Inspect actual final AAC against verified source-bound PCM; never listening QA."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess

import numpy as np

from .audio_audit import _pcm, audit_editorial_audio
from .download_support import digest
from .source_audio import SAMPLE_RATE, SILENT_PEAK_LIMIT, _decode


def inspect_final_original_audio(project):
    """Read-only report for current original windows, independent of their positions.

    Source PCM is reconstructed from original media by audit_editorial_audio.
    AAC is compared to that verified source PCM after the recorded global gain,
    excluding 100 ms of codec/ramp boundary effects. Exact digital silence is
    required only of the separate PCM narration/music stems, not AAC residuals.
    Silent demonstrations instead require an AAC interior peak <= 1e-6.
    """
    project=Path(project).resolve();out=project/'rendered';movie=out/'one-minute-final.mp4'
    checks={k:False for k in ('current_pcm_audit','final_aac_format','final_duration',
        'original_windows_signal_preserved','inputs_unchanged')}
    result=dict(reviewed_at=datetime.now(timezone.utc).isoformat(),status='technical_fail',passed=False,
        final_path=str(movie),checks=checks,windows=[],subjective_listening_verified=False,
        aac_interpretation='PCM voice/music must be exactly zero inside original windows. Sound-window interiors are compared with verified source PCM; silent_demo interiors must have peak <= 1e-6. Codec boundary ringing is excluded for 100 ms at most.',
        limits=['Technical signal, identity and duration checks only; no actual listening.',
                'Correlation > 0.98 and relative RMS error < 0.20 are engineering checks, not a perceptual quality score.',
                'The original source may contain its own speech or music; only added narration/music is muted.'])
    bindings={}
    def require(value,message):
        if not value:raise ValueError(message)
    def read(path):
        bindings[str(path)]=digest(path)
        return json.loads(path.read_text(encoding='utf-8-sig'))
    try:
        result['final_sha256']=digest(movie);bindings[str(movie)]=result['final_sha256']
        timeline=read(out/'timeline.json');sound=read(out/'source-audio.json')
        duration=timeline['duration_seconds'];count=round(duration*SAMPLE_RATE)
        result.update(duration_seconds=duration,
            original_audio_seconds=sum(w['end']-w['start'] for w in sound['windows'] if w['mode']!='silent_demo'),
            silent_demo_seconds=sum(w['end']-w['start'] for w in sound['windows'] if w['mode']=='silent_demo'),stem_sha256=sound['stems'])
        audit=audit_editorial_audio(project,out,timeline,duration)
        result['pcm_audit_checks']=audit['checks']
        require(audit['passed'],'Current PCM audit failed: '+audit['details'].get('error','unknown'))
        bindings.update(audit['details']['input_sha256']);checks['current_pcm_audit']=True
        probe=json.loads(subprocess.run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(movie)],capture_output=True,check=True,timeout=120).stdout)
        tracks=[s for s in probe['streams'] if s['codec_type']=='audio']
        require(len(tracks)==1 and tracks[0]['codec_name']=='aac' and int(tracks[0]['sample_rate'])==48000 and tracks[0]['channels']==2,'Expected one 48 kHz stereo AAC track')
        checks['final_aac_format']=True
        final=_decode(movie)
        require(abs(float(probe['format']['duration'])-duration)<.08 and abs(len(final)-count)<=2048,'Encoded duration differs from timeline/PCM')
        checks['final_duration']=True
        result['decoded_audio_samples']=len(final)
        original=_pcm(out/'source-bed.wav',count)
        voice=_pcm(out/'narration-bed.wav',count);music=_pcm(out/'music-bed.wav',count)
        for window in sound['windows']:
            begin,end=round(window['start']*SAMPLE_RATE),round(window['end']*SAMPLE_RATE)
            # Small windows still need at least 20 ms of meaningful interior.
            edge=min(round(.1*SAMPLE_RATE),(end-begin)//4)
            require(end-begin-2*edge>=round(.02*SAMPLE_RATE),'Original window too short for signal review')
            reference=original[begin+edge:end-edge].astype('float64')/32768*sound['mix_gain']
            encoded=final[begin+edge:end-edge].astype('float64')
            require(reference.shape==encoded.shape,'Final AAC truncates original window')
            silent = window['mode']=='silent_demo'
            peak=float(np.abs(encoded).max())
            if silent:
                require(not np.any(reference),'Silent demo source bed is not silent')
                signal_pass=peak<=SILENT_PEAK_LIMIT
            else:
                ref_energy=float(np.sum(reference*reference));actual_energy=float(np.sum(encoded*encoded))
                require(ref_energy>1e-10 and actual_energy>1e-10,'Original or final window is digitally silent')
                corr=float(np.sum(reference*encoded)/np.sqrt(ref_energy*actual_energy))
                nrmse=float(np.sqrt(np.sum((reference-encoded)**2)/ref_energy))
                signal_pass=corr>.98 and nrmse<.20
            voice_count=int(np.count_nonzero(voice[begin:end]));music_count=int(np.count_nonzero(music[begin:end]))
            row=dict(asset=window['asset'],mode=window['mode'],page_url=window['page_url'],source_sha256=window['source_sha256'],
                source_start=window['source_start'],source_end=window['source_end'],timeline_start=window['start'],timeline_end=window['end'],
                duration_seconds=(end-begin)/SAMPLE_RATE,narration_pcm_nonzero_samples=voice_count,added_music_pcm_nonzero_samples=music_count,
                final_aac_interior_peak=peak,aac_boundary_excluded_seconds=edge/SAMPLE_RATE,
                signal_check='near_silence' if silent else 'source_correlation',
                technical_pass=bool(voice_count==music_count==0 and signal_pass))
            if silent:row['silent_peak_limit']=SILENT_PEAK_LIMIT
            else:row.update(final_aac_interior_correlation=corr,final_aac_interior_normalized_rmse=nrmse)
            result['windows'].append(row)
        require(all(w['technical_pass'] for w in result['windows']),'Final AAC window differs materially from verified original sound')
        checks['original_windows_signal_preserved']=True
        require(all(digest(path)==sha for path,sha in bindings.items()),'Files changed during audio review')
        checks['inputs_unchanged']=True
        result['passed']=True;result['status']='technical_pass'
    except (ValueError,KeyError,TypeError,OSError,RuntimeError,subprocess.SubprocessError) as exc:
        result['error']=f'{type(exc).__name__}: {exc}'
    result['input_sha256']=bindings
    return result
