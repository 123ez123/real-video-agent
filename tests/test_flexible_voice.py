"""Offline variable-length narration checks; no listening or platform claim."""
import asyncio
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import wave

import numpy as np
import pytest

from real_video_agent import minute_voice as voice


def script(**overrides):
    data=dict(voice='zh-CN-YunxiNeural',voice_profile='expressive_natural',
              timing_mode='natural',clauses=['先看这个真实片段。','现在继续解释这个结果。'])
    data.update(overrides)
    return data


@pytest.mark.parametrize('duration',[5,24.5,57.18,79.6,120,179])
def test_natural_timing_does_not_stretch_or_shorten_any_valid_length(duration):
    result=voice.retiming_plan(script(),duration)
    assert result['tempo_ratio']==1
    assert result['target_seconds']==duration
    assert result['tail_padding_seconds']==0
    assert result['total_duration_seconds']*30==pytest.approx(round(result['total_duration_seconds']*30))
    assert .5<=result['total_duration_seconds']-.35-duration<.534


@pytest.mark.parametrize('duration',[0,4.999,479.9,480,float('nan'),float('inf')])
def test_natural_duration_budget_includes_head_and_tail_hold(duration):
    with pytest.raises(ValueError):voice.retiming_plan(script(),duration)


def test_natural_eight_minute_cap_is_supported_and_still_includes_holds():
    assembly=voice.resolve_timing(script(max_duration_seconds=480))
    assert assembly['max_duration_seconds']==480
    assert voice.retiming_plan(script(max_duration_seconds=480),479.1)['total_duration_seconds']<=480
    with pytest.raises(ValueError,match='within 480 seconds'):
        voice.retiming_plan(script(max_duration_seconds=480),479.7)


@pytest.mark.parametrize('extra',[
    dict(timing_mode='typo'),dict(pauses_after=[1]),dict(pauses_after='4'),
    dict(pauses_after=[float('nan'),0]),dict(pauses_after=[float('inf'),0]),
    dict(pauses_after=[True,0]),dict(pauses_after=[-1,0]),dict(pauses_after=[61,0]),
    dict(pauses_after=[.001,0]),dict(timing_mode='fixed',pauses_after=[1,0]),
    dict(max_duration_seconds=481),dict(max_duration_seconds=True),
    dict(max_duration_seconds=10,pauses_after=[6,6]),dict(end_hold_seconds=-1),
])
def test_invalid_pause_or_budget_is_rejected_before_any_network_work(extra):
    with pytest.raises(ValueError):voice.resolve_timing(script(**extra))


def offline_voice(monkeypatch):
    calls=[]
    class OfflineTTS:
        def __init__(self,text,**kwargs):self.text=text;calls.append((text,kwargs))
        async def stream(self):
            yield dict(type='audio',data=b'offline compressed-audio placeholder')
            yield dict(type='WordBoundary',text=self.text,offset=1000000,duration=28000000)
    monkeypatch.setitem(sys.modules,'edge_tts',SimpleNamespace(Communicate=OfflineTTS))
    def decode_fixture(args):
        # Replace only remote-audio decoding with known PCM. The production
        # prepare function really assembles/writes/reads the WAV and windows.
        assert '-af' not in args, 'Natural mode must not retime PCM after assembly'
        seconds=2.87 if Path(args[-1]).stem=='000' else 3.12
        sound=np.full(round(seconds*48000),.12,dtype=np.float32)
        voice.write_wav(args[-1],np.concatenate([np.zeros(4800),sound,np.zeros(4800)]))
    monkeypatch.setattr(voice,'command',decode_fixture)
    return calls


def execute(root,data):
    (root/'script.json').write_text(json.dumps(data),encoding='utf-8')
    return asyncio.run(voice.prepare(root,allow_free_online=True))


def test_pause_windows_are_frame_exact_true_pcm_silence_and_shift_words(tmp_path,monkeypatch):
    offline_voice(monkeypatch)
    result=execute(tmp_path,script(pauses_after=[2.017,1.2]))
    assert result['tempo_ratio']==1 and result['subjective_listening_verified'] is False
    audio=voice.read_wav(tmp_path/'voice/narration.wav')
    assert (tmp_path/'voice/narration.wav').read_bytes()==(tmp_path/'voice/narration-raw.wav').read_bytes()
    assert len(audio)/48000==pytest.approx(result['raw_seconds'])
    assert result['raw_seconds']==pytest.approx(result['raw_speech_seconds']+result['regular_gap_seconds']+
                                               result['alignment_gap_seconds']+result['inserted_pause_seconds'])
    for window in result['pause_windows']:
        assert window['start']*30==pytest.approx(window['start_frame'])
        assert window['end']*30==pytest.approx(window['end_frame'])
        assert window['duration']*30==pytest.approx(window['end_frame']-window['start_frame'])
        begin=round((window['start']-.35)*48000);end=round((window['end']-.35)*48000)
        assert end>begin and np.count_nonzero(audio[begin:end])==0
        assert 0<=result['clauses'][window['clause_index']]['alignment_gap_seconds']<1/30
        for clause in result['clauses']:
            assert clause['end']<=window['start']+1e-9 or clause['start']>=window['end']-1e-9
            for word in clause['words']:
                assert word['end']<=window['start']+1e-9 or word['start']>=window['end']-1e-9
    assert result['clauses'][1]['start']==pytest.approx(result['pause_windows'][0]['end'])
    assert result['pause_windows'][0]['duration']==pytest.approx(61/30)
    assert result['pause_windows'][0]['requested_duration']==2.017
    with wave.open(str(tmp_path/'voice/narration.wav')) as wav:
        assert (wav.getnchannels(),wav.getsampwidth(),wav.getframerate())==(1,2,48000)


def test_changing_only_original_audio_windows_reuses_voice_cache(tmp_path,monkeypatch):
    calls=offline_voice(monkeypatch)
    first=execute(tmp_path,script(pauses_after=[1,0]))
    second=execute(tmp_path,script(pauses_after=[4,2]))
    assert len(calls)==2
    assert [c['synthesis_identity'] for c in first['clauses']]==[c['synthesis_identity'] for c in second['clauses']]
    alignment_delta=second['alignment_gap_seconds']-first['alignment_gap_seconds']
    assert second['raw_seconds']-first['raw_seconds']==pytest.approx(5+alignment_delta)
    assert second['clauses'][1]['start']-first['clauses'][1]['start']==pytest.approx(3)
    assert first['raw_speech_seconds']==second['raw_speech_seconds']


def test_invalid_windows_do_not_make_a_tts_call(tmp_path,monkeypatch):
    calls=offline_voice(monkeypatch)
    with pytest.raises(ValueError):execute(tmp_path,script(pauses_after=[-1,0]))
    assert calls==[]


def test_chapter_animation_reuses_tts_cache_and_shifts_measured_words(tmp_path,monkeypatch):
    from real_video_agent.editorial_timeline import section_windows
    from real_video_agent.chapter_motion import title_audio_checks
    calls=offline_voice(monkeypatch)
    first=execute(tmp_path,script(pauses_after=[2,0]))
    title=dict(before_clause=1,title='让动作说话',number=1,chapter_id='main',duration_seconds=2.8)
    second=execute(tmp_path,script(pauses_after=[2,0],chapter_titles=[title]))
    assert len(calls)==2  # Same two cached voices; no request for a title.
    assert second['tempo_ratio']==1
    assert second['clauses'][1]['start']-first['clauses'][1]['start']==pytest.approx(2.8)
    assert second['clauses'][1]['words'][0]['start']-first['clauses'][1]['words'][0]['start']==pytest.approx(2.8)
    assert second['pause_windows']==first['pause_windows']  # Existing source window stays intact.
    windows=section_windows(second)
    assert [w['mode'] for w in windows]==['narration','original','chapter_title','narration']
    assert all(a['end_frame']==b['start_frame'] for a,b in zip(windows,windows[1:]))
    shots=[dict(kind='chapter_title',clause=1,**{k:second['chapter_title_windows'][0][k] for k in ('start_frame','end_frame')})]
    checks=title_audio_checks(tmp_path,second,[],shots)
    assert all(checks.values())
    w=second['chapter_title_windows'][0]
    assert title_audio_checks(tmp_path,second,[dict(start=w['start'],end=w['end'])],shots)['chapter_titles_no_captions'] is False


@pytest.mark.parametrize('title',[
    dict(before_clause=0,title='X',duration_seconds=2.8),
    dict(before_clause=True,title='X',duration_seconds=2.8),
    dict(before_clause=1,title='X',duration_seconds=float('nan')),
    dict(before_clause=1,title='',duration_seconds=2.8),
])
def test_invalid_title_prevents_tts(tmp_path,monkeypatch,title):
    calls=offline_voice(monkeypatch)
    with pytest.raises(ValueError):execute(tmp_path,script(chapter_titles=[title]))
    assert not calls
