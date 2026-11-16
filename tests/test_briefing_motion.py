import pytest
from real_video_agent import briefing_motion as m


def test_semantic_state_progress_and_rework():
    spec={'mechanism':'flow_check','step_seconds':1,'rework':True}
    assert m.state(spec,1.5)['path'][2]=='process'
    assert m.state(spec,4.5)['path'][2]=='retry'
    assert m.state(spec,8.5)['path'][2]=='return'
    assert m.state(spec,10)['done']
    assert len({m.frame(spec,t).tobytes() for t in [0,.5,1,1.5,3,4,4.5,8]})==8

@pytest.mark.parametrize('spec',[{'mechanism':'fake_ui'},{'mechanism':'flow_check','command':'bad'},{'mechanism':'flow_check','step_seconds':0},{'mechanism':'flow_check','labels':['one']},{'mechanism':'flow_check','rework':'yes'}])
def test_parameter_whitelist(spec):
    with pytest.raises(ValueError):m.validate(spec)


def test_existing_output_rejected(tmp_path):
    path=tmp_path/'x.mp4';path.write_text('keep')
    with pytest.raises(ValueError):m.render({'mechanism':'flow_check'},path)
    assert path.read_text()=='keep'


def test_sequence_has_no_tool_retry_or_return_loop():
    spec={'mechanism':'sequence','labels':['资格','领取','账单'],'step_seconds':1,
          'status_labels':{'process':'办理当前步骤','check':'核对账单条件'}}
    m.validate(spec)
    assert all(m.state(spec,t)['path'][2] not in ('retry','return') for t in range(10))
    assert m.state(spec,5)['done']
    assert m.frame(spec,4).size==(1200,454)


@pytest.mark.parametrize('status',[{'unknown':'x'},{'process':'x'*21},{'check':'a\nb'},'bad'])
def test_invalid_status_labels(status):
    with pytest.raises(ValueError,match='status labels'):m.validate({'mechanism':'flow_check','status_labels':status})
