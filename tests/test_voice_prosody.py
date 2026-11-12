"""Offline delivery regressions; no network service or listening claim."""
import asyncio
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from real_video_agent import minute_voice as voice


def script(**overrides):
    return dict(voice='zh-CN-YunxiNeural',voice_profile='expressive_natural',
                clauses=['看这个镜头！','但细节仍需修改。','我的判断是，先用于预演。'],**overrides)


def test_intents_change_delivery_without_rewriting_narration():
    data=script(prosody=['hook','turn','verdict'])
    result=voice.resolve_prosody(data)
    assert [x['rate'] for x in result]==['+14%','+8%','+9%']
    assert result[1]['gap_seconds']>result[0]['gap_seconds']
    assert data['clauses'][0]=='看这个镜头！'


@pytest.mark.parametrize('entry',[
    'shout',{'rate':'+18%'},{'rate':'-3%'},{'pitch':'+5Hz'},
    {'gap_seconds':float('nan')},{'gap_seconds':float('inf')},
    {'gap_seconds':0},{'gap_seconds':True},{'style':'angry'},42,
])
def test_invalid_delivery_fails_before_synthesis(entry):
    with pytest.raises(ValueError):
        voice.resolve_prosody(script(prosody=['hook',entry,'verdict']))


@pytest.mark.parametrize('prosody',[[],['hook'],{},'hook'])
def test_mismatched_delivery_cannot_silently_shift_sentence_intent(prosody):
    with pytest.raises(ValueError,match='exactly one'):
        voice.resolve_prosody(script(prosody=prosody))


@pytest.mark.parametrize('seconds',[56.0,57.2,58.6])
def test_short_valid_delivery_is_never_slowed_to_fill_time(seconds):
    plan=voice.retiming_plan(script(),seconds)
    assert plan['tempo_ratio']==1
    assert plan['tail_padding_seconds']==pytest.approx(58.6-seconds)


@pytest.mark.parametrize('seconds',[55.999,60.359,72,float('nan'),float('inf'),0])
def test_extreme_lengths_reject_instead_of_crushing_or_stretching(seconds):
    with pytest.raises(ValueError):voice.retiming_plan(script(),seconds)


def test_natural_speedup_is_bounded_and_legacy_stays_compatible():
    assert voice.retiming_plan(script(),58.6*1.03)['tempo_ratio']==pytest.approx(1.03)
    assert voice.retiming_plan({'minimum_tempo_ratio':1},58.6*1.17)['tempo_ratio']==pytest.approx(1.17)
    legacy={'voice':'test','rate':'+18%','pitch':'+5Hz','gap_seconds':.065,'clauses':['abc']}
    delivery=voice.resolve_prosody(legacy)[0]
    config=voice.synthesis_config(legacy,'abc',delivery)
    expected=dict(text='abc',voice='test',rate='+18%',pitch='+5Hz',provider='edge-tts')
    assert config==expected
    assert voice.synthesis_identity(config)==voice.synthesis_identity(expected)


def test_cached_audio_changes_with_voice_controls_not_silence_gap():
    data=script();delivery=voice.resolve_prosody(data)[0]
    initial=voice.synthesis_identity(voice.synthesis_config(data,'hello',delivery))
    for changed in (dict(delivery,rate='+6%'),dict(delivery,pitch='+0Hz')):
        assert voice.synthesis_identity(voice.synthesis_config(data,'hello',changed))!=initial
    assert voice.synthesis_identity(voice.synthesis_config(data,'hello',dict(delivery,gap_seconds=.22)))==initial


def test_prepare_applies_each_control_and_reuses_only_matching_audio(tmp_path,monkeypatch):
    calls=[]
    class OfflineTTS:
        def __init__(self,text,**kwargs):self.text=text;calls.append((text,kwargs))
        async def stream(self):
            yield {'type':'audio','data':b'offline audio fixture'}
            yield dict(type='WordBoundary',text=self.text,offset=1000000,duration=280000000)
    monkeypatch.setitem(sys.modules,'edge_tts',SimpleNamespace(Communicate=OfflineTTS))
    samples=np.concatenate([np.zeros(4800),np.full(28*48000,.1),np.zeros(4800)])
    def offline_command(args):
        # The test isolates delivery/cache/timestamps; it makes no codec claim.
        voice.write_wav(Path(args[-1]),samples if '-af' not in args else samples[:4800])
    monkeypatch.setattr(voice,'command',offline_command)
    data=script();data['clauses']=data['clauses'][:2];data['prosody']=['hook','turn']
    def execute():
        (tmp_path/'script.json').write_text(json.dumps(data),encoding='utf-8')
        return asyncio.run(voice.prepare(tmp_path,allow_free_online=True))
    report=execute()
    assert [call[1]['rate'] for call in calls]==['+14%','+8%']
    assert report['tempo_ratio']==1 and report['subjective_listening_verified'] is False
    assert report['clauses'][0]['applied_gap_seconds']==.18
    assert report['clauses'][-1]['applied_gap_seconds']==0
    assert report['clauses'][1]['start']-report['clauses'][0]['end']==pytest.approx(.18)
    execute();assert len(calls)==2
    data['prosody'][1]='evidence';execute()
    assert len(calls)==3 and calls[-1][1]['rate']=='+10%'
    data['prosody'][1]={'intent':'evidence','gap_seconds':.21};execute()
    assert len(calls)==3  # An assembly pause does not invalidate the MP3.
    data['prosody'][1]={'rate':'+80%'}
    with pytest.raises(ValueError):execute()
    assert len(calls)==3


def test_unknown_profile_is_not_silently_downgraded():
    data=script();data['voice_profile']='expressive_typo'
    with pytest.raises(ValueError,match='Unknown voice profile'):voice.resolve_prosody(data)
