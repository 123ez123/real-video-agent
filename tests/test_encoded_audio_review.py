"""Real AAC encodes exercise source preservation and wrong-final rejection."""
import json
import subprocess

import pytest

from real_video_agent.encoded_audio_review import inspect_final_original_audio
from real_video_agent.source_audio import mix_editorial_audio
from test_audio_audit import film


def encode(root,audio='mix.wav',duration=4):
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i',f'color=c=blue:s=64x64:r=30:d={duration}',
        '-i',str(root/'rendered'/audio),'-c:v','libx264','-preset','ultrafast','-c:a','aac','-b:a','192k',
        '-t',str(duration),str(root/'rendered/one-minute-final.mp4')],check=True,capture_output=True)


def prepare(film):
    root,out,timeline,_=film
    (out/'timeline.json').write_text(json.dumps(timeline),encoding='utf-8')
    encode(root)
    return root


def test_real_final_aac_preserves_original_and_pcm_silence(film):
    root=prepare(film);result=inspect_final_original_audio(root)
    assert result['passed'],result
    assert result['windows'][0]['final_aac_interior_correlation']>.98
    assert result['windows'][0]['narration_pcm_nonzero_samples']==0
    assert result['windows'][0]['added_music_pcm_nonzero_samples']==0
    assert result['final_sha256'] and not result['subjective_listening_verified']


def test_final_with_wrong_audio_track_does_not_pass_good_stem_report(film):
    root=prepare(film);encode(root,audio='music-bed.wav')
    result=inspect_final_original_audio(root)
    assert not result['passed']


def test_truncated_final_fails_duration(film):
    root=prepare(film);encode(root,duration=2)
    result=inspect_final_original_audio(root)
    assert not result['passed'] and not result['checks']['final_duration']


def test_changed_stem_rejected_before_encoded_review(film):
    root=prepare(film)
    with (root/'rendered/narration-bed.wav').open('ab') as f:f.write(b'changed')
    result=inspect_final_original_audio(root)
    assert not result['passed'] and not result['checks']['current_pcm_audit']


def test_windows_are_read_dynamically_not_hardcoded(film):
    root,out,timeline,_=film
    timeline['shots'][0]['start']=2
    timing=dict(start_offset=0,clauses=[dict(start=0,end=2),dict(start=3,end=4)])
    (root/'voice/timing.json').write_text(json.dumps(timing),encoding='utf-8')
    mix_editorial_audio(root,out,timing,timeline['shots'],timeline['assets'],4)
    root=prepare(film);result=inspect_final_original_audio(root)
    assert result['passed'],result
    assert result['windows'][0]['timeline_start']==2
