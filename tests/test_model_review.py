import copy
import pytest
from real_video_agent.model_review import release_check, validate_review
from real_video_agent.download_support import classify_failure


def fixture():
    config={'as_of_date':'2026-11-12','recent_days':30}
    topic={'release':{'model_version':'Model Z 2','date':'2026-11-09','event':'model_release','source_id':'official'}}
    sources={'official':{'kind':'primary','original_page_read':True,'model_version':'Model Z 2','release_date':'2026-11-09'},
             'tester':{'kind':'community','model_version':'Model Z 2','test_conditions':{'effort':'unknown'}}}
    beats=[dict(assessment=side,claim_basis='creator_report',attributed=True,scope='one animation task',caveat='single run',source_ids=['tester'],visual_source_ids=['tester']) for side in ('strength','weakness')]
    brief={'review_scope':'animation tasks','limitations':['not all coding'],'beats':beats}
    return config,topic,sources,brief


def test_recent_model_date_and_version_guards():
    c,t,e,b=fixture()
    assert release_check(t,e,c)['age_days']==3
    for day in ('2025-11-09','2026-11-13'):
        bad=copy.deepcopy(t);bad['release']['date']=day
        old=copy.deepcopy(e);old['official']['release_date']=day
        with pytest.raises(ValueError,match='recent window'):release_check(bad,old,c)
    e['official']['model_version']='Model Z 1'
    with pytest.raises(ValueError,match='version'):release_check(t,e,c)


def test_model_assessments_require_two_sides_and_matching_footage():
    c,t,e,b=fixture();assert validate_review(b,t,e,c)['assessments']==['strength','weakness']
    b['beats'].pop()
    with pytest.raises(ValueError,match='both strength'):validate_review(b,t,e,c)
    c,t,e,b=fixture();b['beats'][0]['visual_source_ids']=['unrelated']
    with pytest.raises(ValueError,match='bound'):validate_review(b,t,e,c)
    c,t,e,b=fixture();e['tester']['model_version']='Model Z 1'
    with pytest.raises(ValueError,match='version'):validate_review(b,t,e,c)


def test_tls_disconnect_is_not_a_certificate_validation_failure():
    assert classify_failure(RuntimeError('[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol'),'download')=='network_error'
    assert classify_failure(RuntimeError('[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed'),'download')=='tls_verification'


def test_comment_can_only_use_the_test_it_replies_to():
    c,t,e,b=fixture();e['tester']['url']='https://example.org/test'
    e['comment']={'discusses_source_id':'tester','reply_to_url':'https://example.org/test'}
    b['beats'].append(dict(community_source_id='comment',source_ids=['comment','tester'],visual_source_ids=['tester']))
    validate_review(b,t,e,c)
    e['comment']['reply_to_url']='https://example.org/unrelated'
    with pytest.raises(ValueError,match='parent'):validate_review(b,t,e,c)


def test_screenshot_summary_stays_above_credits():
    from real_video_agent.minute_pipeline import screenshot_text_layout,source_video_filter
    lines,height=screenshot_text_layout('Peter：京都秋日广告，画面和音乐由代码完成')
    assert len(lines)<=2
    assert 330+height+18+(len(lines)-1)*45+42<865
    assert 'hstack' in source_video_filter({'comparison_layout':'stacked_to_side_by_side'})
    assert 'hstack' not in source_video_filter({'comparison_layout':'stacked_to_side_by_side','community_capture':True})
