import copy
from pathlib import Path
from unittest.mock import patch
import pytest
from real_video_agent.core import PipelineError,sha
from real_video_agent.demo_renderer import validate_plan,plain,stamp

@pytest.fixture
def inputs(tmp_path):
    (tmp_path/'v.mp4').write_bytes(b'video');(tmp_path/'a.wav').write_bytes(b'audio');h=sha(tmp_path/'v.mp4')
    proof=dict(model='Example 2',creator='Official',primary_source_url='https://example.com/model',work='sample',evidence_quote='Model example',evidence_source_url='https://example.com/model',reviewer='human',source_video_sha256=h,asset_sha256=h,source_identity_reviewed=True,on_screen_result_reviewed=True,evidence_type='original-creator-demonstration',is_illustrative_substitute=False)
    registry={'assets':[{'id':'v','file':'v.mp4','model_provenance':proof,'reviewed_ranges':[{'start':0,'end':10,'description':'checked'}]}]}
    plan={'model':'Example 2','segments':[{'asset_id':'v','source_start':0,'duration':3,'audio_file':'a.wav','label':'示例','narration_scene_reviewed':True,'review_note':'Matches demonstration','captions':[{'start':0,'end':1,'text':'生成演示。'}]}]}
    return tmp_path,plan,registry

def fakeprobe(p):
    return {'format':{'duration':'10' if Path(p).suffix=='.mp4' else '2'},'streams':[{'codec_type':'video' if Path(p).suffix=='.mp4' else 'audio'}]}

def test_valid(inputs):
    with patch('real_video_agent.demo_renderer.probe',side_effect=fakeprobe):assert len(validate_plan(*inputs))==1

@pytest.mark.parametrize('change',[{'source_start':9},{'duration':float('nan')},{'narration_scene_reviewed':False},{'audio_file':'../outside.wav'},{'duration':1},{'label':'{\\an7}attack'},{'captions':[{'start':0,'end':4,'text':'too long'}]}])
def test_invalid(inputs,change):
    root,plan,reg=inputs;plan['segments'][0].update(change)
    with patch('real_video_agent.demo_renderer.probe',side_effect=fakeprobe),pytest.raises(PipelineError):validate_plan(root,plan,reg)

def test_source_mutation(inputs):
    root,plan,reg=inputs;(root/'v.mp4').write_bytes(b'changed')
    with pytest.raises(PipelineError,match='bytes'):validate_plan(root,plan,reg)

def test_reviewed_range_required(inputs):
    root,plan,reg=inputs;reg['assets'][0]['reviewed_ranges']=[{'start':5,'end':10}]
    with patch('real_video_agent.demo_renderer.probe',side_effect=fakeprobe),pytest.raises(PipelineError,match='human-reviewed'):validate_plan(root,plan,reg)

def test_time():assert stamp(61.25)=='0:01:01.25'
