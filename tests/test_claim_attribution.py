"""Binding checks only: synthetic images are not real source review evidence."""
from copy import deepcopy

from PIL import Image
import pytest

from real_video_agent.claim_attribution import attribution_statement_sha256,validate_attribution
from real_video_agent.download_support import digest


def fixture(root,actor='model_workflow'):
    image=root/'original.png';Image.new('RGB',(700,400),'white').save(image)
    statement=dict(id='production-credit',quote='It graded it, added the titles, and made the music and sound effects with ElevenLabs.',
                   source_subject='It',resolved_actor=actor,scope='creator_report',
                   review_note='Fixture annotation: host must inspect the original and contextual antecedent in real use.',capture_sha256=digest(image))
    source=dict(id='source',url='https://example.org/original',author='Creator',attribution_statements=[statement],
                capture=dict(path='original.png',sha256=digest(image),page_url='https://example.org/original',
                             visible_author='Creator',method='browser_screenshot'))
    beat=dict(text='作者称，这套工作流还完成调色、标题和音效。',source_ids=['source'],community_source_id='source',
              screenshot_summary='作者报告的工作流能力，未独立复现')
    check=dict(source_id='source',statement_id=statement['id'],statement_sha256=attribution_statement_sha256(statement),
               actor=actor,scope=statement['scope'],reviewed_text=beat['text'],reviewed_summary=beat['screenshot_summary'])
    beat['attribution_checks']=[check]
    return {'beats':[beat]},{'source':source}


def test_host_interpretation_is_bound_without_claiming_automatic_coreference(tmp_path):
    brief,evidence=fixture(tmp_path);before=deepcopy((brief,evidence))
    report=validate_attribution(tmp_path,brief,evidence,required=True)
    assert report['checks']==1 and report['required_beats']==1
    assert report['bindings'][0]['actor']=='model_workflow'
    assert report['bindings'][0]['scope']=='creator_report'
    assert report['semantic_fact_verification'] is False
    assert any('cannot understand pronouns' in x for x in report['limits'])
    assert (brief,evidence)==before


def test_wrong_human_attribution_is_rejected_even_with_unchanged_source_and_text(tmp_path):
    brief,evidence=fixture(tmp_path)
    brief['beats'][0]['attribution_checks'][0]['actor']='creator'
    with pytest.raises(ValueError,match='actor conflicts'):validate_attribution(tmp_path,brief,evidence)


def test_unknown_source_actor_cannot_become_definite_in_beat_annotation(tmp_path):
    brief,evidence=fixture(tmp_path,actor='unknown')
    assert validate_attribution(tmp_path,brief,evidence)['bindings'][0]['actor']=='unknown'
    brief['beats'][0]['attribution_checks'][0]['actor']='model_workflow'
    with pytest.raises(ValueError,match='unknown cannot become'):validate_attribution(tmp_path,brief,evidence)


@pytest.mark.parametrize('actor',['creator','model_workflow','external_tool','mixed','unknown'])
def test_supported_actors_are_explicit_enum_values(tmp_path,actor):
    brief,evidence=fixture(tmp_path,actor=actor)
    assert validate_attribution(tmp_path,brief,evidence)['checks']==1


@pytest.mark.parametrize('field,value,error',[
    ('text','A newly rewritten narration','Narration changed'),
    ('screenshot_summary','A newly rewritten screenshot summary','summary changed'),
    ('source_ids',['another-source'],'source must support'),
])
def test_current_beat_must_match_the_exact_previously_reviewed_input(tmp_path,field,value,error):
    brief,evidence=fixture(tmp_path);brief['beats'][0][field]=value
    with pytest.raises(ValueError,match=error):validate_attribution(tmp_path,brief,evidence)


@pytest.mark.parametrize('field,value',[
    ('quote','The creator manually graded it.'),('source_subject','The creator'),
    ('review_note','A different host interpretation'),('resolved_actor','creator'),
    ('scope','observed'),
])
def test_same_statement_id_cannot_hide_a_source_annotation_change(tmp_path,field,value):
    brief,evidence=fixture(tmp_path);evidence['source']['attribution_statements'][0][field]=value
    with pytest.raises(ValueError,match='statement changed'):validate_attribution(tmp_path,brief,evidence)


def test_scope_cannot_turn_a_creator_report_into_observed_fact(tmp_path):
    brief,evidence=fixture(tmp_path)
    brief['beats'][0]['attribution_checks'][0]['scope']='observed'
    with pytest.raises(ValueError,match='scope conflicts'):validate_attribution(tmp_path,brief,evidence)


@pytest.mark.parametrize('field',['quote','source_subject','review_note','resolved_actor','scope','capture_sha256'])
def test_incomplete_source_review_is_rejected(tmp_path,field):
    brief,evidence=fixture(tmp_path);evidence['source']['attribution_statements'][0][field]=''
    with pytest.raises(ValueError,match='statement needs'):validate_attribution(tmp_path,brief,evidence)


def test_source_screenshot_bytes_must_remain_the_original_reviewed_image(tmp_path):
    brief,evidence=fixture(tmp_path)
    Image.new('RGB',(700,400),'black').save(tmp_path/'original.png')
    with pytest.raises(ValueError,match='bytes changed'):validate_attribution(tmp_path,brief,evidence)


def test_new_capture_hash_invalidates_old_statement_review(tmp_path):
    brief,evidence=fixture(tmp_path)
    Image.new('RGB',(700,400),'black').save(tmp_path/'original.png')
    evidence['source']['capture']['sha256']=digest(tmp_path/'original.png')
    with pytest.raises(ValueError,match='different source capture'):validate_attribution(tmp_path,brief,evidence)


@pytest.mark.parametrize('field,value', [('url','https://example.org/different'),('author','Another person'),('id','different')])
def test_changed_source_identity_is_rejected(tmp_path,field,value):
    brief,evidence=fixture(tmp_path);evidence['source'][field]=value
    with pytest.raises(ValueError,match='identity'):validate_attribution(tmp_path,brief,evidence)


def test_nonimage_bytes_cannot_pass_with_a_matching_hash(tmp_path):
    brief,evidence=fixture(tmp_path);(tmp_path/'original.png').write_text('<html>not an original screenshot</html>')
    statement=evidence['source']['attribution_statements'][0]
    statement['capture_sha256']=evidence['source']['capture']['sha256']=digest(tmp_path/'original.png')
    brief['beats'][0]['attribution_checks'][0]['statement_sha256']=attribution_statement_sha256(statement)
    with pytest.raises(ValueError,match='not a valid original image'):validate_attribution(tmp_path,brief,evidence)


def test_capture_outside_project_is_rejected_before_reading(tmp_path):
    brief,evidence=fixture(tmp_path);evidence['source']['capture']['path']='../outside.png'
    with pytest.raises(ValueError,match='outside project'):validate_attribution(tmp_path,brief,evidence)


@pytest.mark.parametrize('mode',['missing','ambiguous'])
def test_statement_id_must_identify_one_reviewed_statement(tmp_path,mode):
    brief,evidence=fixture(tmp_path)
    if mode=='missing':brief['beats'][0]['attribution_checks'][0]['statement_id']='absent'
    else:evidence['source']['attribution_statements']*=2
    with pytest.raises(ValueError,match='missing or ambiguous'):validate_attribution(tmp_path,brief,evidence)


def test_required_community_beat_cannot_skip_review_but_old_optional_inputs_can(tmp_path):
    brief,evidence=fixture(tmp_path);brief['beats'][0].pop('attribution_checks')
    assert validate_attribution(tmp_path,brief,evidence)['checks']==0
    with pytest.raises(ValueError,match='needs attribution review'):validate_attribution(tmp_path,brief,evidence,required=True)
    brief['beats'][0].pop('community_source_id')
    assert validate_attribution(tmp_path,brief,evidence,required=True)['checks']==0
    brief['beats'][0]['community_capture']=None
    with pytest.raises(ValueError,match='needs attribution review'):validate_attribution(tmp_path,brief,evidence,required=True)


def test_a_different_supporting_source_cannot_replace_displayed_posts_review(tmp_path):
    brief,evidence=fixture(tmp_path);beat=brief['beats'][0]
    beat['source_ids'].append('displayed');beat['community_source_id']='displayed'
    with pytest.raises(ValueError,match='Displayed community source'):validate_attribution(tmp_path,brief,evidence,required=True)


def test_nonscreenshot_beat_may_have_explicit_attribution_review_with_empty_summary(tmp_path):
    brief,evidence=fixture(tmp_path);beat=brief['beats'][0]
    beat.pop('community_source_id');beat.pop('screenshot_summary')
    beat['attribution_checks'][0]['reviewed_summary']=''
    assert validate_attribution(tmp_path,brief,evidence,required=True)['checks']==1


def test_per_beat_requirement_is_enforced_without_global_capture_requirement(tmp_path):
    brief,evidence=fixture(tmp_path);beat=brief['beats'][0]
    beat.pop('community_source_id');beat['attribution_required']=True
    report=validate_attribution(tmp_path,brief,evidence)
    assert report['checks']==1 and report['required_beats']==1
    beat.pop('attribution_checks')
    with pytest.raises(ValueError,match='needs attribution review'):validate_attribution(tmp_path,brief,evidence)


def test_false_per_beat_flag_does_not_override_global_requirement(tmp_path):
    brief,evidence=fixture(tmp_path);beat=brief['beats'][0]
    beat['attribution_required']=False;beat.pop('attribution_checks')
    with pytest.raises(ValueError,match='needs attribution review'):validate_attribution(tmp_path,brief,evidence,required=True)


@pytest.mark.parametrize('flag',[None,0,1,'true','false'])
def test_per_beat_attribution_requirement_must_be_boolean(tmp_path,flag):
    brief,evidence=fixture(tmp_path);brief['beats'][0]['attribution_required']=flag
    with pytest.raises(ValueError,match='attribution_required must be boolean'):
        validate_attribution(tmp_path,brief,evidence)
