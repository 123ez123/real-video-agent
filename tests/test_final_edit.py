"""Synthetic tests only: test signoffs are not real editorial approval."""
import json
import pytest
from test_script_development import fixture,review
from real_video_agent import script_development as w
from real_video_agent import final_edit as f
from real_video_agent.writing_assignment import export_text


def write(p,x):p.write_text(json.dumps(x))


def signed(root,changed=False):
    _,p,b,e=w.inputs(root);request=json.loads((root/'research/final-edit-request.json').read_text())
    final=dict(base_sha256=request['base_sha256'],sha256=w.fingerprint(p,b,e),editor='synthetic-independent-editor',method='independent_agent_final_edit',verdict='pass',edits=[dict(beat_index=0,reason='synthetic clarity fix')] if changed else [],observations=[dict(aspect=x,observation='synthetic observation') for x in f.ASPECTS])
    write(root/'research/final-edit-review.json',final);return final


def prepared(root):
    fixture(root);review(root,'fact');review(root,'cold');return f.begin(root)


def test_missing_final_editor_blocks_export_and_begin_is_idempotent(tmp_path):
    packet=prepared(tmp_path);assert f.begin(tmp_path)==packet
    assert w.PRACTITIONER_OPENING in packet["instructions"]
    with pytest.raises(ValueError):export_text(tmp_path)
    signed(tmp_path);assert export_text(tmp_path)['audio_generated'] is False


def test_actual_change_invalidates_old_reviews_then_can_recover(tmp_path):
    prepared(tmp_path);b=json.loads((tmp_path/'brief.json').read_text());b['beats'][0]['text']='润色后的测试文本';write(tmp_path/'brief.json',b);signed(tmp_path,True)
    assert w.check(tmp_path)['reviews']=={'fact':'invalid_or_stale','cold':'invalid_or_stale'}
    with pytest.raises(ValueError):export_text(tmp_path)
    review(tmp_path,'fact');review(tmp_path,'cold');assert export_text(tmp_path)['status']=='independently_reviewed_text_exported'


@pytest.mark.parametrize('case',['stale','writer','revise','unreported_change','source_change','corrupt_baseline','missing_aspect','contradictory_issues'])
def test_invalid_final_signatures_fail_closed(tmp_path,case):
    prepared(tmp_path);final=signed(tmp_path)
    if case=='stale':final['sha256']='old'
    if case=='writer':final['editor']='test-writer'
    if case=='revise':final['verdict']='revise'
    if case=='unreported_change':final['edits']=[dict(beat_index=0,reason='no actual change')]
    if case=='missing_aspect':final['observations'].pop()
    if case=='contradictory_issues':final['issues']=['still unclear']
    if case=='source_change':
        p=tmp_path/'research/evidence.json';e=json.loads(p.read_text());e['sources'][0]['url']='https://example.org/changed';write(p,e)
    if case=='corrupt_baseline':
        p=tmp_path/'research/final-edit-request.json';r=json.loads(p.read_text());r['base_sha256']='bad';write(p,r)
    write(tmp_path/'research/final-edit-review.json',final)
    with pytest.raises(ValueError):export_text(tmp_path)


def test_cannot_begin_before_independent_pass_or_reset_changed_base(tmp_path):
    fixture(tmp_path)
    with pytest.raises(ValueError):f.begin(tmp_path)
    review(tmp_path,'fact');review(tmp_path,'cold');f.begin(tmp_path)
    b=json.loads((tmp_path/'brief.json').read_text());b['beats'][0]['text']='new';write(tmp_path/'brief.json',b);review(tmp_path,'fact');review(tmp_path,'cold')
    with pytest.raises(ValueError):f.begin(tmp_path)


def test_interruption_after_request_before_config_still_blocks(tmp_path):
    prepared(tmp_path);(tmp_path/'episode.json').unlink()
    assert f.begin(tmp_path)['schema']=='final-edit-request/v1'
    with pytest.raises(ValueError):export_text(tmp_path)
    signed(tmp_path);assert export_text(tmp_path)['audio_generated'] is False
