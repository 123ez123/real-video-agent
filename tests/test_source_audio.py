"""Real PCM/FFmpeg integration for original sound and narration-free passages."""
import subprocess
import wave

import numpy as np
import pytest

from real_video_agent.download_support import digest
from real_video_agent.source_audio import mix_editorial_audio, original_windows


def wav(path,samples):
    with wave.open(str(path),'wb') as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(48000)
        f.writeframes((np.asarray(samples)*32767).astype('<i2').tobytes())


def pcm(path):
    with wave.open(str(path),'rb') as f:
        assert (f.getnchannels(),f.getsampwidth(),f.getframerate())==(2,2,48000)
        return np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').reshape(-1,2)


@pytest.fixture
def audio_project(tmp_path):
    (tmp_path/'voice').mkdir();out=tmp_path/'rendered';out.mkdir()
    source=tmp_path/'source.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=blue:s=64x64:r=30:d=4',
                    '-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=4',
                    '-c:v','libx264','-preset','ultrafast','-c:a','aac','-shortest',str(source)],check=True,capture_output=True)
    assets={'a':dict(file=str(source),sha256=digest(source),duration_seconds=4,page_url='https://example.org/original')}
    t=np.arange(6*48000)/48000
    narration=.1*np.sin(2*np.pi*220*t);narration[48000:2*48000]=0;narration[3*48000:4*48000]=0
    wav(tmp_path/'voice/narration.wav',narration);wav(out/'music-original.wav',.015*np.sin(2*np.pi*110*t))
    timing=dict(start_offset=0,clauses=[dict(start=0,end=1),dict(start=2,end=3),dict(start=4,end=6)])
    shots=[dict(kind='video',mode='immersive',asset='a',start=1,duration=1,source_start=.5),
           dict(kind='video',mode='immersive',asset='a',start=3,duration=1,source_start=2)]
    return tmp_path,out,timing,shots,assets


def test_real_original_sound_windows_have_no_narration_or_added_music(audio_project):
    root,out,timing,shots,assets=audio_project
    report=mix_editorial_audio(root,out,timing,shots,assets,6)
    source=pcm(out/'source-bed.wav');voice=pcm(out/'narration-bed.wav');music=pcm(out/'music-bed.wav');mix=pcm(out/'mix.wav')
    assert len(mix)==6*48000 and report['source_seconds']==2
    assert report['narration_silent_in_original_windows'] and report['music_silent_in_original_windows']
    for start,end in [(1,2),(3,4)]:
        sl=slice(start*48000,end*48000)
        assert np.max(np.abs(source[sl]))>1000
        assert not np.any(voice[sl]) and not np.any(music[sl])
        # This original source is quieter than the safety ceiling; no gain loss.
        assert np.max(np.abs(mix[sl]-source[sl]))<=1
    assert not np.any(source[:48000]) and not np.any(source[2*48000:3*48000])
    assert np.max(np.abs(voice[:45000]))>1000
    assert all(w['source_sha256']==assets['a']['sha256'] for w in report['windows'])
    assert not report['subjective_listening_verified']


def test_narration_overlap_rejected_instead_of_silently_cutting_words(audio_project):
    root,out,timing,shots,assets=audio_project;timing['clauses'][0]['end']=1.2
    with pytest.raises(ValueError,match='Narration overlaps'):mix_editorial_audio(root,out,timing,shots,assets,6)
    assert not (out/'mix.wav').exists()


def test_original_source_without_audio_is_rejected(audio_project):
    root,out,timing,shots,assets=audio_project;source=root/'silent.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=red:s=64x64:r=30:d=4',
                    '-an','-c:v','libx264','-preset','ultrafast',str(source)],check=True,capture_output=True)
    assets['a'].update(file=str(source),sha256=digest(source))
    with pytest.raises(ValueError,match='no audio stream'):mix_editorial_audio(root,out,timing,shots,assets,6)


def test_changed_source_bytes_cannot_reuse_original_sound_approval(audio_project):
    root,out,timing,shots,assets=audio_project;assets['a']['sha256']='old'
    with pytest.raises(ValueError,match='source changed'):mix_editorial_audio(root,out,timing,shots,assets,6)


def quote_fixture():
    assets={'a':dict(sha256='reviewed-hash',duration_seconds=20,page_url='https://example.org/quote')}
    evidence=dict(transcript='This is the complete original sentence.',speaker='Original speaker',source_url=assets['a']['page_url'],
                  source_sha256='reviewed-hash',source_start=4,source_end=10,boundaries_reviewed=True,
                  review_method='original_caption_and_visual_context',review_note='Complete caption passage and visual context reviewed; not heard')
    shots=[dict(kind='video',mode='quote',asset='a',start=2,duration=3,source_start=4,quote_evidence=evidence),
           dict(kind='video',mode='quote',asset='a',start=5,duration=3,source_start=7,quote_evidence=evidence)]
    return shots,assets


def test_quoted_complete_passage_can_span_contiguous_render_segments():
    shots,assets=quote_fixture();windows=original_windows(shots,assets,12)
    assert len(windows)==1 and windows[0]['source_start']==4 and windows[0]['source_end']==10


def test_fractional_quote_decodes_only_reviewed_pcm_and_pads_output_tail(audio_project,monkeypatch):
    import real_video_agent.source_audio as module
    root,out,timing,_,assets=audio_project
    evidence=dict(transcript='Whole sentence.',speaker='Speaker',source_url=assets['a']['page_url'],
        source_sha256=assets['a']['sha256'],source_start=.5,source_end=1.14,boundaries_reviewed=True,
        review_method='original_caption_and_visual_context',review_note='Full caption boundaries checked')
    shots=[dict(kind='video',mode='quote',asset='a',start=1,duration=20/30,source_start=.5,
                source_duration=.64,quote_evidence=evidence)]
    original_decode=module._decode;requests=[]
    def decode(path,**kwargs):
        if str(path)==assets['a']['file']:requests.append(kwargs)
        return original_decode(path,**kwargs)
    monkeypatch.setattr(module,'_decode',decode)
    report=mix_editorial_audio(root,out,timing,shots,assets,6)
    assert requests==[dict(start=.5,duration=.64)]
    sound=pcm(out/'source-bed.wav');begin=48000;exact_end=begin+30720;frame_end=begin+32000
    assert np.any(sound[exact_end-2400:exact_end-1440])
    assert not np.any(sound[exact_end:frame_end])
    assert report['windows'][0]['source_end']==pytest.approx(1.14)
    assert report['source_seconds']==pytest.approx(.64)


@pytest.mark.parametrize('change',[dict(transcript=''),dict(boundaries_reviewed=False),dict(source_sha256='wrong'),
                                  dict(source_end=11),dict(review_method='automatic_asr'),dict(speaker=''),dict(source_url='https://example.org/other')])
def test_quote_rejects_missing_changed_or_unverified_passage(change):
    shots,assets=quote_fixture();shots[0]['quote_evidence'].update(change)
    with pytest.raises(ValueError):original_windows(shots,assets,12)


def test_quote_cut_short_does_not_pass_with_original_full_transcript():
    shots,assets=quote_fixture();shots[1]['duration']=2
    with pytest.raises(ValueError,match='cut before or after'):original_windows(shots,assets,12)


@pytest.mark.parametrize('change',[dict(start=-1),dict(duration=0),dict(duration=float('nan')),dict(source_start=19),dict(kind='document')])
def test_invalid_original_window_is_rejected(change):
    shots,assets=quote_fixture();shots[0].update(change)
    with pytest.raises(ValueError):original_windows(shots,assets,12)


def test_windows_do_not_overlap_and_are_not_reordered_silently():
    shots,assets=quote_fixture();shots[1]['start']=4
    with pytest.raises(ValueError,match='overlap'):original_windows(shots,assets,12)
