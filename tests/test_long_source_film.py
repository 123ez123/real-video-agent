"""Run the long encode suite with RUN_LONG_FILM_QA=1. All inputs are diagnostic fixtures."""
import json
import os
import wave

import numpy as np
import pytest
from real_video_agent import briefing_film as film
from real_video_agent.editorial_gates import audio_packet
from test_briefing_preview_review import project, save


def test_source_bounds_ignore_longer_audio(tmp_path):
    path = tmp_path/'short-picture.mp4'
    film.command(['ffmpeg','-v','error','-f','lavfi','-i','color=s=128x72:d=1',
                  '-f','lavfi','-i','sine=d=3','-c:v','libx264','-c:a','aac',path])
    assert film.probe(path) == pytest.approx(1)


@pytest.mark.skipif(os.getenv('RUN_LONG_FILM_QA') != '1', reason='opt-in long media encodes')
@pytest.mark.parametrize('seconds,rate,cuts', [(305,'25',1),(318,'30000/1001',18),(325,'24000/1001',65)])
def test_long_source_render(project,seconds,rate,cuts):
    root=project
    asset=root/'clock.mp4'
    film.command(['ffmpeg','-v','error','-f','lavfi','-i',f'testsrc=size=320x180:rate={rate}',
                  '-vf',"drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf:text='%{pts}':fontsize=25:x=12:y=14",
                  '-t',seconds+1,'-c:v','libx264','-pix_fmt','yuv420p','-threads',2,'-preset','ultrafast',asset])
    # One audible marker each second permits independent checks of encoded audio timing.
    sample_rate=16000
    t=np.arange(sample_rate)/sample_rate
    pulse=(np.sin(2*np.pi*440*t)*((t>=.10)&(t<.25))*5000).astype('<i2')
    with wave.open(str(root/'voice/narration.wav'),'wb') as f:
        f.setparams((1,2,sample_rate,0,'NONE','not compressed'))
        for _ in range(seconds):f.writeframesraw(pulse.tobytes())
    boundaries=[round(i*seconds*25/cuts)/25 for i in range(cuts+1)]
    clauses=[]; shots=[]; beats=[]
    sha=film.sha(asset)
    for i,(start,end) in enumerate(zip(boundaries,boundaries[1:])):
        line=f'时间线测试 {i+1}'
        clauses.append(dict(text=line,raw_start=start,raw_end=end,words=[
            dict(text=line,char_start=0,char_end=len(line),raw_start=start+.1,raw_end=start+.8)]))
        beats.append(dict(text=line,source_ids=['clock']))
        shots.append(dict(kind='video',beat_index=i,start=start,end=end,source_start=start,path=asset.name,
                          sha256=sha,source_id='clock',label='官方演示',headline='长片工程测试 · 合成时钟'))
    save(root/'voice/timing.json',dict(tempo_ratio=1,sha256=film.sha(root/'voice/narration.wav'),clauses=clauses))
    save(root/'brief.json',dict(beats=beats))
    save(root/'script.json',dict(clauses=[b['text'] for b in beats]))
    # Rebind the existing unit-test fixture after changing its waveform and script.
    packet=audio_packet(root)
    save(root/'research/promotion.json',dict(audio_packet_sha256=packet['sha256'],audio_input_sha256=packet['inputs']))
    review=json.loads((root/'research/audio-review.json').read_text())
    save(root/'research/audio-review.json',dict(review,sha256=packet['sha256']))
    save(root/'research/film-plan.json',dict(scope='private-source-news-film',edition='工程测试',
         sources={'clock':dict(url='https://example.org/fixture',author='合成信号',title='诊断时钟',
                               published_at='2026-12-01',rights_note='Synthetic test fixture')},shots=shots))
    report=film.render(root)
    target=root/report['output_file']
    streams=json.loads(film.command(['ffprobe','-v','error','-show_streams','-of','json',target]).stdout)['streams']
    video,audio=streams
    assert int(video['nb_frames']) == seconds*25
    assert (audio['profile'],audio['channels'],audio['sample_rate']) == ('LC',2,'48000')
    assert abs(float(audio['duration'])-seconds)<.025
    samples=np.frombuffer(film.command(['ffmpeg','-v','error','-i',target,'-vn','-ac','1','-ar',sample_rate,
                                       '-f','f32le','-']).stdout,dtype='<f4')
    for sec in range(seconds):
        block=samples[sec*sample_rate:(sec+1)*sample_rate]
        active=np.flatnonzero(abs(block)>.015)
        assert active.size and abs(active[0]/sample_rate-.10)<.01 and abs(active[-1]/sample_rate-.25)<.01
    print(f'PASS {seconds}s {rate} fps input {cuts} shots {video["nb_frames"]} frames {target}',flush=True)
