"""Voice adapter contracts with synthetic audio; no model inference or listening QA."""
import json
import sys
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
import pytest
from real_video_agent import demo_voice as voice
from real_video_agent.core import PipelineError
from real_video_agent.cli import main


@pytest.fixture
def local_voice(tmp_path,monkeypatch):
    model=tmp_path/'model';model.mkdir()
    for name in ['model.onnx','lexicon.txt','tokens.txt','dict','date.fst','number.fst','phone.fst']:
        (model/name).touch()
    project=tmp_path/'project';project.mkdir()
    script={'model':'Example 2','segments':[{'asset_id':'demo','duration':5,'source_start':0,
        'texts':['这是第一句。','这是第二句。'],'label':'演示','review_note':'Reviewed','narration_scene_reviewed':True}]}
    (project/'demo-script.json').write_text(json.dumps(script))
    state={'generated':0,'writes':[],'commands':[],'sample':lambda:SimpleNamespace(samples=np.ones(16000,dtype=np.float32)*.1,sample_rate=16000)}
    class TTS:
        def __init__(self,*a,**kw):pass
        def generate(self,*a,**kw):
            state['generated']+=1
            return state['sample']()
    ctor=lambda **kwargs:kwargs
    module=SimpleNamespace(OfflineTts=TTS,OfflineTtsConfig=ctor,OfflineTtsModelConfig=ctor,OfflineTtsVitsModelConfig=ctor)
    monkeypatch.setitem(sys.modules,'sherpa_onnx',module)
    monkeypatch.setitem(sys.modules,'soundfile',SimpleNamespace(write=lambda *a,**kw:state['writes'].append((a,kw))))
    monkeypatch.setattr(voice,'run',lambda command:state['commands'].append(command))
    monkeypatch.setattr('real_video_agent.core.duration',lambda path:2.7)
    return project,model,state


def test_adapter_emits_measured_clause_plan_without_semantic_claim(local_voice):
    project,model,state=local_voice
    result=voice.prepare_voice(project,model)
    plan=json.loads((project/'demo-plan.json').read_text(encoding="utf-8"))
    segment=plan['segments'][0]
    assert result['subjective_listening_verified'] is False
    assert len(segment['captions'])==2
    assert segment['captions'][0]['end']<segment['captions'][1]['start']
    assert segment['captions'][-1]['end']<5
    assert segment['audio_file']=='voice/000.wav'
    assert segment['narration_scene_reviewed'] is True
    assert 'texts' not in segment
    assert state['generated']==2 and len(state['writes'])==1 and len(state['commands'])==1


@pytest.mark.parametrize('samples,rate',[([],16000),([float('nan')],16000),([0.1],0),([[.1,.1]],16000),([0.0]*100,16000)])
def test_rejects_invalid_or_silent_audio(local_voice,samples,rate):
    project,model,state=local_voice
    state['sample']=lambda:SimpleNamespace(samples=samples,sample_rate=rate)
    with pytest.raises(PipelineError):voice.prepare_voice(project,model)
    assert not (project/'demo-plan.json').exists()


def test_rejects_sample_rate_changes_between_clauses(local_voice):
    project,model,state=local_voice
    state['sample']=lambda:SimpleNamespace(samples=np.ones(1000)*.1,sample_rate=16000 if state['generated']==1 else 24000)
    with pytest.raises(PipelineError,match='sample rate changed'):voice.prepare_voice(project,model)


def test_rejects_excessive_speedup(local_voice):
    project,model,state=local_voice
    state['sample']=lambda:SimpleNamespace(samples=np.ones(160000)*.1,sample_rate=16000)
    with pytest.raises(PipelineError,match='too long'):voice.prepare_voice(project,model)


def test_plan_temp_symlink_does_not_overwrite(local_voice):
    project,model,state=local_voice
    other=project/'keep.txt';other.write_text('keep')
    (project/'demo-plan.json.tmp').symlink_to(other)
    with pytest.raises(PipelineError,match='Unsafe'):voice.prepare_voice(project,model)
    assert other.read_text(encoding="utf-8")=='keep' and state['generated']==0


def test_cli_routes_prepare_voice():
    with patch.object(voice,'prepare_voice',return_value={}) as prepare:
        assert main(['prepare-demo-voice','project','--model-dir','model'])==0
        prepare.assert_called_once_with('project','model')
