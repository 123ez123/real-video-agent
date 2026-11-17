from copy import deepcopy
import pytest
from test_briefing_workflow import fixture
from real_video_agent import briefing_workflow as b


def ready():
    c,p,e=fixture(); c['require_director_contract']=True
    p['briefing_plan']['director']={k:'synthetic contract test' for k in ('audience_question','throughline','ordering_reason','closing_payoff')}
    for s in p['briefing_plan']['stories']:
        s['decision']=dict(conclusion='结论',suitable_for='适合谁',not_established='未知',next_action='核实',depth_reason='重要',basis='editorial_inference',source_ids=s['source_ids'])
        s['transition']='转场'
        s['visual_evidence']=dict(mode='explainer_mg',reason='没有可用素材，解释关系')
        p['beats'][s['detail_beat_indices'][0]]['text']='转场。结论。适合谁。'
    return c,p,e


def test_pass_and_legacy():
    b.validate(*ready()); b.validate(*fixture())


@pytest.mark.parametrize('case',['missing','narration','source','test','footage'])
def test_reject(case):
    c,p,e=ready();s=p['briefing_plan']['stories'][0]
    if case=='missing':s['decision'].pop('conclusion')
    if case=='narration':s['decision']['conclusion']='未播出的结论'
    if case=='source':s['decision']['source_ids']=['nonexistent']
    if case=='test':s['decision']['basis']='attributed_test'
    if case=='footage':s['visual_evidence']['mode']='source_footage'
    with pytest.raises(ValueError):b.validate(c,p,e)
