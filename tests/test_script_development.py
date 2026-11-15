import json
from copy import deepcopy
import pytest
from real_video_agent import script_development as w
from real_video_agent.download_support import write_json


def fixture(root):
    evidence={'s':{'id':'s','url':'https://example.org/source','original_page_read':True}}
    beats=[dict(text='这是测试事实。',claim_type='fact',source_ids=['s'],claim_basis='原文第一段。'),dict(text='这是明确推断。',claim_type='inference',source_ids=['s'],claim_basis='上述事实的有限推断。',inference_boundary='不保证未来结果。')]
    brief={'title':'fixture','beats':beats}
    plan=dict(schema='script-development/v1',writer='test-writer',angles=[dict(id=str(i),core_question=f'不同问题{i}？',promise='给出对应答案',visual_opportunity='来源画面',limitation='不能外推',evidence_chain=[dict(source_id='s',claim='已记录事实',locator='第一段')]) for i in range(3)],selected_angle_id='0',selection_reason='证据与观众问题最匹配',question_chain=[dict(question='为什么？',answer_beats=[0,1],source_ids=['s'])],visual_plan=[dict(beat_index=i,mode='card',asset_status='needs_asset',description='图文说明',why_this_visual='显示当前证据',source_ids=['s']) for i in range(2)])
    (root/'research').mkdir(exist_ok=True)
    write_json(root/w.PLAN,plan);write_json(root/'brief.json',brief);write_json(root/'research/evidence.json',{'sources':list(evidence.values())})
    return plan,brief,evidence


def review(root,role,verdict='pass'):
    _,p,b,e=w.inputs(root);sha=w.fingerprint(p,b,e)
    r=dict(role=role,sha256=sha,reviewer='test-'+role,method='independent_agent_text_review',verdict=verdict,issues=[] if verdict=='pass' else [dict(beat_indices=[0],change='修改这条具体断言')],observations=[dict(aspect=a,beat_indices=list(range(len(b['beats']))),observation='测试夹具中的具体审核观察') for a in w.REVIEW_ASPECTS[role]])
    write_json(root/f'research/writing-review-{role}.json',r);return r


def test_two_independent_reviews_and_exact_revision(tmp_path):
    fixture(tmp_path);assert w.check(tmp_path)['status']=='awaiting_independent_reviews'
    with pytest.raises(ValueError):w.require_current_reviews(tmp_path,{})
    review(tmp_path,'fact');review(tmp_path,'cold')
    result=w.require_current_reviews(tmp_path,{})
    assert result['status']=='text_ready_for_host_compile'
    assert not result['semantic_quality_verified_by_program'] and not result['user_approved']
    b=json.loads((tmp_path/'brief.json').read_text());b['beats'][0]['text']='改写后。';write_json(tmp_path/'brief.json',b)
    assert w.check(tmp_path)['reviews']=={'fact':'invalid_or_stale','cold':'invalid_or_stale'}
    with pytest.raises(ValueError):w.require_current_reviews(tmp_path,{})


def test_revise_history_and_no_production_state_changes(tmp_path):
    fixture(tmp_path);(tmp_path/'flow').mkdir();(tmp_path/'flow/state.json').write_text('{"status":"awaiting_agent_tools"}')
    old=(tmp_path/'flow/state.json').read_bytes();review(tmp_path,'fact','revise');review(tmp_path,'cold')
    first=w.checkpoint(tmp_path);assert first['status']=='revision_requested';assert first['repair_requests'][0]['issues'][0]['beat_indices']==[0]
    assert len(list((tmp_path/'research/writing-history').glob('*.json')))==3
    b=json.loads((tmp_path/'brief.json').read_text());b['beats'][0]['text']='返修。';write_json(tmp_path/'brief.json',b)
    second=w.checkpoint(tmp_path);assert second['sha256']!=first['sha256']
    assert (tmp_path/f"research/writing-history/{first['sha256']}.json").exists()
    assert (tmp_path/'flow/state.json').read_bytes()==old


def test_writer_or_same_reviewer_cannot_sign_independence(tmp_path):
    fixture(tmp_path);r=review(tmp_path,'fact');r['reviewer']='test-writer';write_json(tmp_path/'research/writing-review-fact.json',r)
    assert w.check(tmp_path)['reviews']['fact']=='invalid_or_stale'
    r=review(tmp_path,'fact');c=review(tmp_path,'cold');c['reviewer']=r['reviewer'];write_json(tmp_path/'research/writing-review-cold.json',c)
    with pytest.raises(ValueError,match='separate'):w.check(tmp_path)


@pytest.mark.parametrize('change', ['angle_count','same_question','unknown_source','inference_boundary','visual_order','visual_count','visual_source','question_index'])
def test_contract_failures(tmp_path,change):
    p,b,e=fixture(tmp_path)
    if change=='angle_count':p['angles'].pop()
    elif change=='same_question':p['angles'][1]['core_question']=p['angles'][0]['core_question']
    elif change=='unknown_source':p['angles'][0]['evidence_chain'][0]['source_id']='missing'
    elif change=='inference_boundary':del b['beats'][1]['inference_boundary']
    elif change=='visual_order':p['visual_plan'][0]['beat_index']=1
    elif change=='visual_count':p['visual_plan'].pop()
    elif change=='visual_source':p['visual_plan'][0]['source_ids']=['missing']
    elif change=='question_index':p['question_chain'][0]['answer_beats']=[{}]
    with pytest.raises(ValueError):w.validate_draft(p,b,e)


def test_reviews_need_coverage_and_actionable_issues(tmp_path):
    p,b,e=fixture(tmp_path);r=review(tmp_path,'fact');r['observations'].pop()
    with pytest.raises(ValueError):w.validate_review(r,'fact',w.fingerprint(p,b,e),p['writer'],2)
    r=review(tmp_path,'cold','revise');r['issues']=[]
    with pytest.raises(ValueError):w.validate_review(r,'cold',w.fingerprint(p,b,e),p['writer'],2)


def test_evidence_changes_invalidate_reviews(tmp_path):
    fixture(tmp_path);review(tmp_path,'fact');review(tmp_path,'cold')
    e=json.loads((tmp_path/'research/evidence.json').read_text());e['sources'][0]['summary']='revised';write_json(tmp_path/'research/evidence.json',e)
    assert w.check(tmp_path)['status']=='awaiting_independent_reviews'


def test_legacy_optional_and_explicit_required(tmp_path):
    assert w.require_current_reviews(tmp_path,{})=={'enabled':False}
    with pytest.raises(FileNotFoundError):w.require_current_reviews(tmp_path,{'require_script_development':True})


def test_path_escape_rejected(tmp_path):
    (tmp_path/'research').symlink_to(tmp_path.parent,target_is_directory=True)
    with pytest.raises(ValueError):w.path(tmp_path,w.PLAN)


def test_normalized_reviewer_identity_cannot_bypass_independence(tmp_path):
    fixture(tmp_path);r=review(tmp_path,'fact');r['reviewer']=' TEST-WRITER ';write_json(tmp_path/'research/writing-review-fact.json',r)
    assert w.check(tmp_path)['reviews']['fact']=='invalid_or_stale'
    r=review(tmp_path,'fact');c=review(tmp_path,'cold');c['reviewer']=' '+r['reviewer'].upper()+' ';write_json(tmp_path/'research/writing-review-cold.json',c)
    with pytest.raises(ValueError):w.check(tmp_path)


def test_partial_review_file_does_not_approve(tmp_path):
    fixture(tmp_path);(tmp_path/'research/writing-review-fact.json').write_text('{')
    assert w.check(tmp_path)['reviews']['fact']=='invalid_or_stale'


def test_checkpoint_archives_later_reviews_and_repair_history(tmp_path):
    fixture(tmp_path);w.checkpoint(tmp_path);review(tmp_path,'fact','revise');w.checkpoint(tmp_path)
    review(tmp_path,'fact');w.checkpoint(tmp_path)
    files=list((tmp_path/'research/writing-history').glob('*.fact.*.json'))
    assert len(files)==2
    assert {json.loads(x.read_text())['verdict'] for x in files}=={'pass','revise'}


def test_each_answer_needs_its_question_evidence(tmp_path):
    p,b,e=fixture(tmp_path);e['other']={'url':'https://example.org/other'};b['beats'][1]['source_ids']=['other'];p['visual_plan'][1]['source_ids']=['other']
    with pytest.raises(ValueError,match='Each answer'):w.validate_draft(p,b,e)


def test_video_compile_stops_before_script_when_independent_review_missing(tmp_path):
    from real_video_agent import episode
    p,b,e=fixture(tmp_path);b['topic_id']='topic';write_json(tmp_path/'brief.json',b)
    e['s'].update(author='Author',title='Source',kind='primary',summary='Recorded evidence',retrieved_at='2026-11-15',tool_reference='fixture')
    write_json(tmp_path/'research/evidence.json',{'sources':list(e.values())})
    write_json(tmp_path/'episode.json',{'require_script_development':True})
    write_json(tmp_path/'research/selection.json',{'selected':{'id':'topic'}})
    with pytest.raises(ValueError,match='independent writing reviews'):episode.compile_brief(tmp_path)
    assert not (tmp_path/'script.json').exists()


def test_audio_compile_stops_before_script_when_independent_review_missing(tmp_path):
    from real_video_agent import audio_workflow
    fixture(tmp_path)
    write_json(tmp_path/'episode.json',dict(schema='reviewed-audio/v1',scope='audio_only',timing_mode='natural',require_narrative_review=True,require_continuity_review=True,require_audio_review=True,require_script_development=True))
    for name in audio_workflow.REVIEW_FILES:(tmp_path/name).write_text('host draft observations')
    with pytest.raises(ValueError,match='independent writing reviews'):audio_workflow.compile_brief(tmp_path)
    assert not (tmp_path/'script.json').exists()


def test_no_visual_claim_does_not_require_invented_asset(tmp_path):
    p,b,e=fixture(tmp_path);p['visual_plan'][1].update(mode='none',asset_status='not_required',source_ids=[])
    assert w.validate_draft(p,b,e)['beats']==2
