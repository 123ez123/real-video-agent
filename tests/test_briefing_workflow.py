"""Synthetic contract fixtures, never real editorial or listening approvals."""
import json
from copy import deepcopy
import pytest
from real_video_agent import briefing_workflow as b
from real_video_agent import audio_workflow


def fixture(n=5):
    config=dict(schema='reviewed-briefing/v1',production_scope='script_only',
        require_script_development=True,as_of_date='2026-11-16',window_start='2026-11-13')
    evidence={f's{i}':{'url':f'https://example.org/{i}'} for i in range(n)}
    beats=[{'text':'开场','source_ids':['s0']}]
    beats += [{'text':f'总览{i}','source_ids':[f's{i}']} for i in range(n)]
    beats += [{'text':f'详解{i}','source_ids':[f's{i}']} for i in range(n)]
    beats += [{'text':'结尾','source_ids':['s0']}]
    stories=[dict(id=str(i),headline=f'事件{i}',publication_date='2026-11-13',event_date=None,
        date_basis='发布页',event_date_note='未单列事件日期',selection_reason='受众相关',
        source_ids=[f's{i}'],overview_beat_index=i+1,detail_beat_indices=[n+i+1],
        is_model_release=False) for i in range(n)]
    plan=dict(schema='briefing-plan/v1',opening_beat_indices=[0],closing_beat_indices=[2*n+1],
              shortfall_note='只有五条通过来源核查，不凑数。',stories=stories)
    return config,dict(beats=beats,briefing_plan=plan),evidence


@pytest.mark.parametrize('n',[5,10,12,20])
def test_overview_all_then_same_order_details_no_ten_item_ceiling(n):
    c,p,e=fixture(n)
    assert b.validate(c,p,e)['stories']==n
    assert b.validate(c,p,e)['preferred_minimum_met']==(n>=10)


@pytest.mark.parametrize('change',['too_few','missing_shortfall','duplicate','future','old',
    'overview_order','detail_order','source_mismatch','no_closing','unused_beat'])
def test_reject_incomplete_or_misleading_briefing_contract(change):
    c,p,e=fixture(4 if change=='too_few' else 5);plan=p['briefing_plan'];s=plan['stories']
    if change=='missing_shortfall':plan.pop('shortfall_note')
    elif change=='duplicate':s[1]['id']=s[0]['id']
    elif change=='future':s[0]['event_date']='2026-11-17'
    elif change=='old':s[0]['publication_date']='2025-11-13'
    elif change=='overview_order':s[0]['overview_beat_index']=2
    elif change=='detail_order':s[0]['detail_beat_indices'],s[1]['detail_beat_indices']=s[1]['detail_beat_indices'],s[0]['detail_beat_indices']
    elif change=='source_mismatch':p['beats'][1]['source_ids']=['s1']
    elif change=='no_closing':plan['closing_beat_indices']=[]
    elif change=='unused_beat':p['beats'].insert(-1,{'text':'无归属','source_ids':['s0']});plan['closing_beat_indices']=[len(p['beats'])-1]
    with pytest.raises(ValueError):b.validate(c,p,e)


def test_model_release_requires_honest_community_and_audience_context():
    c,p,e=fixture();s=p['briefing_plan']['stories'][0];s['is_model_release']=True
    with pytest.raises(ValueError):b.validate(c,p,e)
    s['model_context']=dict(released_what='新型号',official_claims='厂商声明',suitable_audience='创作者',
        community_limits='未找到可核验独立测试，不编造',community_test_status='not_found',community_source_ids=[])
    b.validate(c,p,e)
    s['model_context']['community_test_status']='available'
    with pytest.raises(ValueError):b.validate(c,p,e)


def test_new_briefing_is_separate_and_does_not_schedule_or_create_audio(tmp_path):
    root=tmp_path/'briefing';b.start(root,'2026-11-16',edition='evening',window_start='2026-11-13')
    config=b.read(root/'episode.json')
    assert config['production_scope']=='script_only' and not config['scheduled']
    assert config['edition']=='evening' and config['require_script_development']
    assert config['require_final_edit'] is True
    assert not (root/'voice').exists()
    original=tmp_path/'deep';audio_workflow.start(original,'单题','2026-11-16')
    assert audio_workflow.read(original/'episode.json')['schema']=='reviewed-audio/v1'
    assert 'briefing_plan' not in audio_workflow.read(original/'episode.json')


def test_visual_first_binds_source_opening_and_story_order(tmp_path):
    root = tmp_path/'visual-briefing'
    b.start(root, '2026-11-16', window_start='2026-11-13', visual_first=True)
    cfg, brief, evidence = fixture()
    stories = brief['briefing_plan']['stories']
    shots = dict(schema='briefing-visual-plan/v1', stories=[
        dict(id=s['id'], selection_reason='source is visible', shots=[
            dict(source_id=s['source_ids'][0], kind='source_footage', locator='0:11–0:13',
                 visible_result='the task completes', claim_supported='completion')]) for s in stories])
    (root/'brief.json').write_text('{}')
    with pytest.raises(ValueError, match='before writing'):
        b.plan_visuals(root, shots)
    (root/'brief.json').unlink()
    recorded = b.plan_visuals(root, shots)
    cfg.update(editorial_order='visual-first', visual_plan=b.read(root/'episode.json')['visual_plan'])
    brief['beats'] = brief['beats'][:1] + brief['beats'][6:]
    brief['briefing_plan'].update(visual_plan_sha256=recorded['visual_plan_sha256'], closing_beat_indices=[6])
    for i, story in enumerate(stories, 1):
        story.pop('overview_beat_index')
        story['detail_beat_indices'] = [i]
    assert b.validate(cfg, brief, evidence)['stories'] == 5
    brief['beats'][0]['source_ids'] = ['s1']
    with pytest.raises(ValueError, match='leading source'):
        b.validate(cfg, brief, evidence)
    brief['beats'][0]['source_ids'] = ['s0']
    stories.reverse()
    with pytest.raises(ValueError, match='story order'):
        b.validate(cfg, brief, evidence)
    cfg['visual_plan']['stories'][0]['shots'][0]['visible_result'] = 'the task fails'
    with pytest.raises(ValueError, match='current visual plan'):
        b.validate(cfg, brief, evidence)


def test_compile_never_skips_independent_review(tmp_path,monkeypatch):
    def reject(*args,**kwargs):
        assert kwargs['require_pass'] is True
        raise ValueError('Review missing')
    monkeypatch.setattr(b,'check',reject)
    monkeypatch.setattr(b,'input_hashes',lambda root:{})
    with pytest.raises(ValueError,match='Review missing'):b.compile_script(tmp_path)
    assert not (tmp_path/'script.md').exists()


def test_audio_handoff_rejects_unreviewed_and_nested_before_creation(tmp_path, monkeypatch):
    source=tmp_path/'source';source.mkdir()
    with pytest.raises(ValueError,match='nonnested'):
        b.prepare_audio(source,source/'audio')
    def reject(*args,**kwargs):raise ValueError('not reviewed')
    monkeypatch.setattr(b,'check',reject)
    monkeypatch.setattr(b,'input_hashes',lambda root:{})
    with pytest.raises(ValueError,match='not reviewed'):
        b.prepare_audio(source,tmp_path/'audio')
    assert not (tmp_path/'audio').exists()


def test_audio_compile_enforces_briefing_before_provider(tmp_path, monkeypatch):
    # Only the earliest briefing validation is tested here, not a semantic review.
    root=tmp_path/'audio';audio_workflow.start(root,'test','2026-11-16')
    for name in audio_workflow.REVIEW_FILES:(root/name).write_text('fixture')
    (root/'brief.json').write_text(json.dumps({'briefing_plan':{}}))
    (root/'research/evidence.json').write_text('{}')
    with pytest.raises(ValueError,match='separate script-only'):
        audio_workflow.compile_brief(root)
    assert not (root/'voice').exists()


def test_community_test_requires_findings_and_same_story_detail_sources():
    c,p,e=fixture();s=p['briefing_plan']['stories'][0];s['is_model_release']=True
    s['model_context']=dict(released_what='型号',official_claims='宣称',suitable_audience='用户',
        community_limits='小样本',community_test_status='available',community_source_ids=['s0'])
    with pytest.raises(ValueError,match='findings'):b.validate(c,p,e)
    s['model_context']['community_findings']='测试观察，非产品事实'
    b.validate(c,p,e)
    s['model_context']['community_source_ids']=['s1']
    with pytest.raises(ValueError,match='this story'):b.validate(c,p,e)
    s['source_ids'].append('s1')
    with pytest.raises(ValueError,match='detailed narration'):b.validate(c,p,e)


def approved_fixture(root):
    # Fully synthetic review fixtures solely for testing byte binding.
    from real_video_agent.narrative_quality import narrative_review_sha256, REVIEW_ASPECTS
    from real_video_agent import script_development as w
    from real_video_agent.download_support import write_json
    c,brief,e=fixture();root.mkdir();(root/'research').mkdir()
    brief['title']='Synthetic fixture'
    for x in brief['beats']:x.update(claim_type='fact',claim_basis='test fixture',delivery='evidence')
    count=len(brief['beats'])
    brief['narrative_plan']=dict(audience=dict(basis='assumed',description='test',basis_note='fixture'),
        situation='test',main_method='value_relevance',main_promise='fixture',
        payoffs=[dict(question='test',setup_beat=0,answer_beats=[1],source_ids=['s0'])],
        continuity=dict(throughline='test',sections=[dict(id='all',question='fixture',contribution='fixture',beat_indices=list(range(count)))],transitions=[]))
    brief['narrative_review']=dict(sha256=narrative_review_sha256(brief,e),reviewer='test-self',verdict='pass',issues=[],continuity_checks=[],observations=[dict(aspect=a,beat_indices=list(range(count)),observation='synthetic') for a in REVIEW_ASPECTS])
    plan=dict(schema='script-development/v1',writer='test-writer',angles=[dict(id=str(i),core_question=f'question{i}',promise='test',visual_opportunity='none',limitation='test',evidence_chain=[dict(source_id='s0',claim='test',locator='fixture')]) for i in range(3)],selected_angle_id='0',selection_reason='test',question_chain=[dict(question='test',answer_beats=[0],source_ids=['s0'])],visual_plan=[dict(beat_index=i,mode='none',asset_status='not_required',description='test',why_this_visual='test',source_ids=[]) for i in range(count)])
    for name,value in [('episode.json',c),('brief.json',brief),('research/evidence.json',e),('research/writing-plan.json',plan)]:write_json(root/name,value)
    for role in w.REVIEW_ASPECTS:
        write_json(root/f'research/writing-review-{role}.json',dict(role=role,sha256=w.fingerprint(plan,brief,e),reviewer='test-'+role,method='independent_agent_text_review',verdict='pass',issues=[],observations=[dict(aspect=a,beat_indices=list(range(count)),observation='synthetic test fixture') for a in w.REVIEW_ASPECTS[role]]))
    for name in audio_workflow.REVIEW_FILES:(root/name).write_text('synthetic test review')
    return root


def test_successful_audio_handoff_preserves_text_reviews_and_no_tts(tmp_path,monkeypatch):
    source=approved_fixture(tmp_path/'source');target=tmp_path/'audio'
    async def forbidden(*args,**kwargs):pytest.fail('prepare_audio must not call TTS')
    monkeypatch.setattr(audio_workflow,'prepare',forbidden)
    assert b.compile_script(source)['status']=='reviewed_script_ready'
    result=b.prepare_audio(source,target)
    assert not result['audio_generated'] and not (target/'voice').exists()
    for name in ('brief.json','research/evidence.json','research/writing-plan.json','research/writing-review-fact.json','research/writing-review-cold.json'):
        assert (source/name).read_bytes()==(target/name).read_bytes()
    x=audio_workflow.read(target/'brief.json');x['briefing_plan']['stories'][0]['overview_beat_index']=2
    (target/'brief.json').write_text(json.dumps(x))
    with pytest.raises(ValueError,match='Overview'):audio_workflow.compile_brief(target)


def test_changed_input_after_check_cannot_be_exported_as_reviewed(tmp_path,monkeypatch):
    source=approved_fixture(tmp_path/'source');original=b.check
    def checked_then_changed(*args,**kwargs):
        result=original(*args,**kwargs)
        x=b.read(source/'brief.json');x['beats'][0]['text']='unreviewed mutation'
        (source/'brief.json').write_text(json.dumps(x))
        return result
    monkeypatch.setattr(b,'check',checked_then_changed)
    with pytest.raises(ValueError,match='inputs changed'):b.compile_script(source)
    assert b.read(source/'research/script-delivery.json')['status']=='inputs_changed_during_compile'
    assert not (source/'script.md').exists()


def final_approved_fixture(root):
    from real_video_agent import final_edit as f, script_development as w
    root=approved_fixture(root)
    request=f.begin(root)
    (root/'research/final-edit-review.json').write_text(json.dumps(dict(
        sha256=request['base_sha256'],base_sha256=request['base_sha256'],editor='test-final',
        method='independent_agent_final_edit',verdict='pass',issues=[],edits=[],
        observations=[dict(aspect=a,observation='synthetic binding fixture') for a in f.ASPECTS])))
    return root


def test_final_review_mutation_after_gate_blocks_compile(tmp_path,monkeypatch):
    source=final_approved_fixture(tmp_path/'source');original=b.check
    def mutate(*a,**kw):
        result=original(*a,**kw)
        path=source/'research/final-edit-review.json';obj=b.read(path);obj['verdict']='revise'
        path.write_text(json.dumps(obj));return result
    monkeypatch.setattr(b,'check',mutate)
    with pytest.raises(ValueError,match='inputs changed'):b.compile_script(source)
    assert not (source/'script.md').exists()


def test_audio_handoff_preserves_final_editor_gate(tmp_path):
    from real_video_agent import script_development as w
    source=final_approved_fixture(tmp_path/'source');target=tmp_path/'audio'
    b.prepare_audio(source,target)
    assert b.read(target/'episode.json')['require_final_edit'] is True
    for name in b.FINAL_INPUTS:assert (source/name).read_bytes()==(target/name).read_bytes()
    assert w.check(target,require_pass=True)['final_edit']['ready']
    (target/'research/final-edit-review.json').unlink()
    with pytest.raises(ValueError):w.check(target,require_pass=True)


def test_new_final_requirement_after_gate_blocks_compile(tmp_path,monkeypatch):
    source=approved_fixture(tmp_path/'source');original=b.check
    def mutate(*a,**kw):
        result=original(*a,**kw)
        (source/'research/final-edit-request.json').write_text('{}')
        (source/'research/final-edit-review.json').write_text('{"verdict":"revise"}')
        return result
    monkeypatch.setattr(b,'check',mutate)
    with pytest.raises(ValueError,match='inputs changed'):b.compile_script(source)
    assert not (source/'script.md').exists()


def test_new_entry_cannot_export_or_handoff_by_skipping_assignment(tmp_path):
    """Use the actual start policy with synthetic passing fact/cold fixtures.

    This explicitly does not invoke writing_assignment.prepare, which was the
    only previous way new briefings opted into the owner's final editor gate.
    """
    from real_video_agent import script_development as w, final_edit as f
    fresh=tmp_path/'new';b.start(fresh,'2026-11-16',window_start='2026-11-13')
    source=approved_fixture(tmp_path/'synthetic')
    config=b.read(fresh/'episode.json')
    # Synthetic fixture lacks a director plan; disable only that unrelated gate.
    config['require_director_contract']=False
    (source/'episode.json').write_text(json.dumps(config))
    assert w.check(source)['reviews']=={'fact':'pass','cold':'pass'}
    assert w.check(source)['final_edit']['ready'] is False
    with pytest.raises((ValueError,FileNotFoundError)):b.compile_script(source)
    with pytest.raises((ValueError,FileNotFoundError)):b.prepare_audio(source,tmp_path/'audio')
    assert not (source/'script.md').exists() and not (tmp_path/'audio').exists()
    request=f.begin(source)
    (source/'research/final-edit-review.json').write_text(json.dumps(dict(
        sha256=request['base_sha256'],base_sha256=request['base_sha256'],editor='test-final',
        method='independent_agent_final_edit',verdict='pass',issues=[],edits=[],
        observations=[dict(aspect=a,observation='synthetic test, not real review') for a in f.ASPECTS])))
    assert b.compile_script(source)['status']=='reviewed_script_ready'
    b.prepare_audio(source,tmp_path/'audio')
    assert b.read(tmp_path/'audio/episode.json')['require_final_edit'] is True
    assert not (tmp_path/'audio/voice').exists()
