"""Actual silent AAC/source-less fixtures and wrong-final audio rejection."""
import json
import subprocess

import pytest

from real_video_agent.download_support import digest
from real_video_agent.source_audio import SILENT_LABEL, mix_editorial_audio, original_windows
from real_video_agent.audio_audit import audit_editorial_audio
from real_video_agent.encoded_audio_review import inspect_final_original_audio
from test_audio_audit import film
from test_encoded_audio_review import encode
from test_editorial_timeline import fixture as timeline_fixture
from real_video_agent.editorial_timeline import original_shots


def silent_source(film, audio=True):
    root,out,timeline,_=film
    source=root/'silent.mp4'
    args=['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=blue:s=64x64:r=30:d=3']
    if audio:args+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-c:a','aac']
    args+=['-c:v','libx264','-preset','ultrafast','-t','3',str(source)]
    subprocess.run(args,check=True,capture_output=True)
    timeline['assets']['a'].update(file=str(source),sha256=digest(source))
    mark_silent(timeline)
    return json.loads((root/'voice/timing.json').read_text())


def mark_silent(timeline):
    shot=timeline['shots'][0]
    shot.update(mode='silent_demo',footage_label=SILENT_LABEL,silent_evidence=dict(
        source_sha256=timeline['assets']['a']['sha256'],source_start=.5,source_end=1.5,
        measured_audio_peak=0,review_note='Official demonstration; reviewed source interval has no audible soundtrack.'))


@pytest.mark.parametrize('has_audio',[True,False])
def test_silent_demo_pcm_and_final_aac_pass_without_correlation(film,has_audio):
    root,out,timeline,_=film
    timing=silent_source(film,has_audio)
    report=mix_editorial_audio(root,out,timing,timeline['shots'],timeline['assets'],4)
    assert report['windows'][0]['input_peak']==0
    audit=audit_editorial_audio(root,out,timeline,4)
    assert audit['passed'],audit
    (out/'timeline.json').write_text(json.dumps(timeline))
    encode(root)
    review=inspect_final_original_audio(root)
    assert review['passed'],review
    window=review['windows'][0]
    assert window['signal_check']=='near_silence' and window['final_aac_interior_peak']<=1e-6
    assert 'final_aac_interior_correlation' not in window
    # A valid PCM report must not approve a final track with added music.
    subprocess.run(['ffmpeg','-v','error','-y','-i',str(out/'music-original.wav'),
                    '-ac','2',str(out/'wrong-stereo.wav')],check=True,capture_output=True)
    encode(root,audio='wrong-stereo.wav')
    wrong=inspect_final_original_audio(root)
    assert not wrong['passed'] and wrong['checks']['current_pcm_audit']
    assert wrong['windows'][0]['final_aac_interior_peak']>1e-6


def test_non_silent_source_cannot_be_declared_silent(film):
    root,out,timeline,_=film
    mark_silent(timeline)
    timing=json.loads((root/'voice/timing.json').read_text())
    with pytest.raises(ValueError,match='source PCM is not near silent'):
        mix_editorial_audio(root,out,timing,timeline['shots'],timeline['assets'],4)


def test_silent_source_still_cannot_be_immersive_original_sound(film):
    root,out,timeline,_=film
    timing=silent_source(film)
    timeline['shots'][0]['mode']='immersive'
    with pytest.raises(ValueError,match='digitally silent'):
        mix_editorial_audio(root,out,timing,timeline['shots'],timeline['assets'],4)


@pytest.mark.parametrize('change',[dict(source_sha256='stale'),dict(source_end=2),dict(measured_audio_peak=.01),
                                   dict(measured_audio_peak=float('nan')),dict(review_note='')])
def test_silent_evidence_is_bound_and_explicit(film,change):
    _,_,timeline,_=film
    mark_silent(timeline)
    timeline['shots'][0]['silent_evidence'].update(change)
    with pytest.raises(ValueError):original_windows(timeline['shots'],timeline['assets'],4)


def test_timeline_preserves_silent_label_evidence_and_reviewed_crop(tmp_path):
    brief,bank,records,timing=timeline_fixture(tmp_path)
    event=brief['beats'][0]['original_after']
    event.update(mode='silent_demo',silent_evidence=dict(source_sha256=records['a']['sha256'],
        source_start=5,source_end=8,measured_audio_peak=0,review_note='Official silent action demonstration'))
    bank['scenes'][1].update(source_crop=[.1,.1,.8,.8],source_crop_reviewed=True,background_style='black')
    sections,_=original_shots(brief,bank,records,timing,root=tmp_path)
    shot=sections[0]['shots'][0]
    assert shot['footage_label']==SILENT_LABEL+' · 局部裁切'
    assert shot['phase']=='无声演示' and shot['silent_evidence']==event['silent_evidence']
    assert shot['source_crop_reviewed'] and shot['source_crop']==[.1,.1,.8,.8]
