from test_briefing_workflow import fixture
from real_video_agent.briefing_text_review import review


def test_diagnostics_keep_legacy_and_do_not_approve():
    _,p,_=fixture();r=review(p)
    assert len(r['warnings'])==6
    assert r['listening_verified'] is False and r['semantic_quality_verified'] is False
    assert r['closing_characters']>0


def test_specialist_disclosure_and_concrete_examples():
    _,p,_=fixture();p['briefing_plan']['director']={'coverage_scope':'specialist','scope_disclosure':'编程专场'}
    p['beats'][0]['text']='编程专场'
    for s in p['briefing_plan']['stories']:
        s['concrete_example']={'text':p['beats'][s['detail_beat_indices'][0]]['text'],'kind':'official_operation','source_ids':s['source_ids']}
    assert not review(p)['warnings']
    p['beats'][0]['text']='综合新闻'
    assert review(p)['warnings']
