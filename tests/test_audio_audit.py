"""Mutation tests using real FFmpeg sources and actual PCM, not claimed flags."""
import json
import subprocess
import wave

import numpy as np
import pytest

from real_video_agent.audio_audit import audit_editorial_audio
from real_video_agent.download_support import digest
from real_video_agent.source_audio import mix_editorial_audio


def write_json(path, value):
    path.write_text(json.dumps(value), encoding='utf-8')


def write_wav(path, data, channels=1):
    with wave.open(str(path), 'wb') as f:
        f.setnchannels(channels); f.setsampwidth(2); f.setframerate(48000)
        f.writeframes(np.asarray(data, dtype='<i2').tobytes())


@pytest.fixture
def film(tmp_path):
    root=tmp_path; out=root/'rendered'; out.mkdir(); (root/'voice').mkdir()
    source=root/'source.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=blue:s=64x64:r=30:d=3',
        '-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=3',
        '-c:v','libx264','-preset','ultrafast','-c:a','aac','-shortest',str(source)],check=True,capture_output=True)
    assets={'a':dict(file=str(source),sha256=digest(source),duration_seconds=3,page_url='https://example.org/source')}
    samples=np.arange(4*48000)/48000
    voice=(np.sin(samples*2*np.pi*220)*3000).astype('<i2'); voice[48000:96000]=0
    write_wav(root/'voice/narration.wav',voice)
    write_wav(out/'music-original.wav',np.sin(samples*2*np.pi*110)*300)
    timing=dict(start_offset=0,clauses=[dict(start=0,end=1),dict(start=2,end=4)])
    write_json(root/'voice/timing.json',timing)
    shots=[dict(kind='video',asset='a',mode='immersive',start=1,duration=1,source_start=.5)]
    timeline=dict(duration_seconds=4,assets=assets,shots=shots)
    report=mix_editorial_audio(root,out,timing,shots,assets,4)
    return root,out,timeline,report


def audit(film):
    root,out,timeline,_=film
    return audit_editorial_audio(root,out,timeline,4)


def save_report(film):
    write_json(film[1]/'source-audio.json',film[3])


def test_real_pcm_reconstruction_and_input_binding_pass(film):
    result=audit(film)
    assert result['passed'],result
    assert all(result['checks'].values())
    assert result['details']['windows'][0]['narration_nonzero_samples']==0
    assert len(result['details']['input_sha256'])==9
    assert not result['details']['subjective_listening_verified']
    assert not result['details']['final_encoded_audio_verified']


def test_fractional_quote_audit_uses_exact_source_span_not_output_frame_window(film):
    root,out,timeline,_=film
    shot=timeline['shots'][0]
    shot.update(mode='quote',duration=20/30,source_duration=.64,
        quote_evidence=dict(transcript='Complete sentence.',speaker='Speaker',
            source_url=timeline['assets']['a']['page_url'],source_sha256=timeline['assets']['a']['sha256'],
            source_start=.5,source_end=1.14,boundaries_reviewed=True,
            review_method='original_caption_and_visual_context',review_note='Full caption passage checked'))
    timing=json.loads((root/'voice/timing.json').read_text(encoding='utf-8'))
    report=mix_editorial_audio(root,out,timing,timeline['shots'],timeline['assets'],4)
    result=audit(film)
    assert result['passed'],result
    assert result['details']['original_audio_seconds']==pytest.approx(.64)
    assert result['details']['original_window_seconds']==pytest.approx(20/30)
    assert result['details']['original_tail_padding_seconds']==pytest.approx(20/30-.64)
    report['source_seconds']=20/30
    write_json(out/'source-audio.json',report)
    rejected=audit(film)
    assert not rejected['passed']
    assert 'Original window total differs' in rejected['details']['error']


@pytest.mark.parametrize('mutation',[
    lambda r:r.update(duration_seconds=3),
    lambda r:r.update(windows=[]),
    lambda r:r['windows'].append(dict(r['windows'][0])),
    lambda r:r.update(source_seconds=0),
    lambda r:r['windows'][0].update(source_start=.6),
    lambda r:r['windows'][0].update(page_url='https://example.org/stale'),
    lambda r:r['windows'][0].update(applied_gain=.5),
    lambda r:r.update(stems={}),
    lambda r:r.update(mix_gain=.5),
])
def test_stale_or_incomplete_report_fails_closed(film,mutation):
    mutation(film[3]);save_report(film)
    result=audit(film)
    assert not result['passed'] and result['details']['error']


def test_missing_report_fails_closed(film):
    (film[1]/'source-audio.json').unlink()
    assert not audit(film)['passed']


def test_forged_zero_flags_and_updated_stem_hash_cannot_hide_voice(film):
    _,out,_,report=film
    path=out/'narration-bed.wav'
    with wave.open(str(path),'rb') as f:
        data=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').reshape(-1,2).copy()
    data[50000:51000]=2000
    write_wav(path,data,channels=2)
    report['stems'][path.name]=digest(path);save_report(film)
    result=audit(film)
    assert result['checks']['audio_stems_current']
    assert not result['passed'] and 'not silent' in result['details']['error']


def test_forged_source_stem_hash_cannot_hide_wrong_sound(film):
    _,out,_,report=film;path=out/'source-bed.wav'
    with wave.open(str(path),'rb') as f:
        data=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').reshape(-1,2).copy()
    data[50000:51000]=0
    write_wav(path,data,channels=2)
    report['stems'][path.name]=digest(path);save_report(film)
    result=audit(film)
    assert result['checks']['audio_stems_current']
    assert not result['passed'] and 'source reconstruction' in result['details']['error']


@pytest.mark.parametrize('name',['source-bed.wav','narration-bed.wav','music-bed.wav','mix.wav'])
def test_truncated_stem_with_updated_hash_is_rejected(film,name):
    _,out,_,report=film
    write_wav(out/name,np.zeros((100,2),dtype='<i2'),channels=2)
    report['stems'][name]=digest(out/name);save_report(film)
    result=audit(film)
    assert not result['passed'] and 'Wrong PCM duration' in result['details']['error']


@pytest.mark.parametrize('input_name',['voice/narration.wav','rendered/music-original.wav'])
def test_changed_input_cannot_reuse_old_mix_report(film,input_name):
    root,_,_,_=film
    write_wav(root/input_name,np.sin(np.arange(4*48000)/48000*2*np.pi*330)*2500)
    result=audit(film)
    assert not result['passed'] and 'differs from current input' in result['details']['error']


def test_changed_timing_overlapping_window_rejected(film):
    root,_,_,_=film
    write_json(root/'voice/timing.json',dict(start_offset=0,clauses=[dict(start=0,end=1.5)]))
    result=audit(film)
    assert not result['passed'] and 'overlaps original window' in result['details']['error']


def test_changed_original_file_rejected(film):
    root,_,_,_=film
    with (root/'source.mp4').open('ab') as f:f.write(b'changed')
    result=audit(film)
    assert not result['passed'] and 'source bytes changed' in result['details']['error']


def test_missing_timeline_window_does_not_accept_reported_extra_window(film):
    film[2]['shots']=[]
    result=audit(film)
    assert not result['passed'] and 'extra original window' in result['details']['error']


def test_nonfinite_duration_fails_without_throwing(film):
    root,out,timeline,_=film
    result=audit_editorial_audio(root,out,timeline,float('nan'))
    assert not result['passed']


def test_conflicting_frame_and_second_window_positions_rejected(film):
    film[2]['shots'][0]['start_frame']=31
    result=audit(film)
    assert not result['passed'] and 'frame position' in result['details']['error']


def test_missing_narration_clauses_rejected(film):
    write_json(film[0]/'voice/timing.json',dict(start_offset=0,clauses=[]))
    result=audit(film)
    assert not result['passed'] and 'requires clauses' in result['details']['error']
