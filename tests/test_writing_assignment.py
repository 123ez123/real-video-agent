import json
import pytest
from real_video_agent.writing_assignment import prepare


def test_actual_assignment_binds_sources_and_is_text_only(tmp_path):
    (tmp_path/'research').mkdir();(tmp_path/'episode.json').write_text('{"as_of_date":"2026-11-17"}')
    (tmp_path/'research/evidence.json').write_text(json.dumps({'x':{'url':'https://example.org','notes':'synthetic test, no real news'}}))
    result=prepare(tmp_path);job=json.loads((tmp_path/'flow/writing-assignment.json').read_text())
    assert result['autonomous_model_called'] is False and job['production_scope']=='script_only'
    from real_video_agent.script_development import PRACTITIONER_OPENING
    assert PRACTITIONER_OPENING in job['instructions']
    h=job['source_sha256']
    (tmp_path/'research/evidence.json').write_text(json.dumps({'x':{'url':'https://example.org','notes':'changed'}}));prepare(tmp_path)
    assert json.loads((tmp_path/'flow/writing-assignment.json').read_text())['source_sha256']!=h
    assert not (tmp_path/'voice').exists()


def test_reject_uninspected_sources(tmp_path):
    (tmp_path/'research').mkdir();(tmp_path/'research/evidence.json').write_text('{"x":{"url":"https://example.org"}}')
    with pytest.raises(ValueError):prepare(tmp_path)


def test_export_requires_current_independent_reviews(tmp_path):
    from test_script_development import fixture,review
    from real_video_agent.writing_assignment import export_text
    fixture(tmp_path)
    with pytest.raises(ValueError):export_text(tmp_path)
    review(tmp_path,'fact');review(tmp_path,'cold')
    result=export_text(tmp_path)
    assert result['status']=='independently_reviewed_text_exported'
    assert result['audio_generated'] is False
    b=json.loads((tmp_path/'brief.json').read_text());b['beats'][0]['text']='changed'
    (tmp_path/'brief.json').write_text(json.dumps(b))
    with pytest.raises(ValueError):export_text(tmp_path)


def test_assignment_requires_labelled_constructed_opening(tmp_path):
    (tmp_path/'research').mkdir();(tmp_path/'episode.json').write_text('{"as_of_date":"2026-11-17"}')
    (tmp_path/'research/evidence.json').write_text('{"s":{"url":"https://example.org","notes":"synthetic"}}')
    prepare(tmp_path)
    instructions=json.loads((tmp_path/'flow/writing-assignment.json').read_text())['instructions']
    assert any('Opening scenarios' in x and 'hypothetical explicitly' in x for x in instructions)
    assert any('not proof of first launch' in x for x in instructions)
    assert any('plain task language' in x and 'factual review' in x for x in instructions)


@pytest.mark.parametrize('config', [{}, {'brand':'EZ'}, {'host_name':'EZ'},
    {'narrator_identity':{'name':'EZ'}},
    {'narrator_identity':{'name':'EZ','user_source_ref':'message:example','user_instruction_quote':' '}}])
def test_identity_defaults_neutral_without_complete_provenance(config):
    from real_video_agent.writing_assignment import narrator_context
    assert narrator_context(config)['mode']=='neutral'


def test_identity_configuration_requires_actual_source_verification():
    from real_video_agent.writing_assignment import narrator_context
    configured={'name':'Example Host','user_source_ref':'message:synthetic',
                'user_instruction_quote':'Synthetic test instruction; not real authorization'}
    result=narrator_context({'narrator_identity':configured})
    assert result['mode']=='requires_host_source_verification'
    assert result['name']=='Example Host'
    assert result['authorization_verified_by_program'] is False


def test_assignment_neutral_default_preserves_historical_text_and_brand(tmp_path):
    (tmp_path/'research').mkdir()
    (tmp_path/'episode.json').write_text('{"brand":"EZ"}')
    (tmp_path/'research/evidence.json').write_text(json.dumps({'x':{'url':'https://example.org','notes':'synthetic'}}))
    old='{"beats":[{"text":"我是 EZ。历史文本"}]}'
    (tmp_path/'brief.json').write_text(old)
    prepare(tmp_path)
    job=json.loads((tmp_path/'flow/writing-assignment.json').read_text())
    assert job['narrator_identity']['mode']=='neutral'
    assert 'Default to no presenter name' in ' '.join(job['instructions'])
    assert (tmp_path/'brief.json').read_text()==old
    assert json.loads((tmp_path/'episode.json').read_text())['brand']=='EZ'


def test_autopilot_new_writing_does_not_default_to_named_host():
    from real_video_agent.autopilot import AUDIENCE_EDITORIAL_CONTRACT
    c=AUDIENCE_EDITORIAL_CONTRACT
    assert 'default to no presenter name; a greeting is optional' in c
    assert 'user_source_ref' in c and 'actual host verification' in c
    assert 'greet the audience as EZ' not in c
    assert '我是 EZ' not in c
    assert 'historical approved scripts/audio' in c


def test_active_writing_guidance_does_not_restore_unverified_name():
    from pathlib import Path
    repo=Path(__file__).resolve().parents[1]
    agents=(repo/'AGENTS.md').read_text()
    skill=(repo/'.dao/skills/real-footage-editorial/SKILL.md').read_text()
    doc=(repo/'docs/spoken-editorial-workflow.md').read_text()
    assert 'hook with a neutral greeting' in agents
    assert 'user_source_ref' in agents
    assert 'the EZ greeting' not in agents
    assert '不带姓名的问候' in skill and '宿主核实授权' in skill
    assert '再自然接“我是 EZ”' not in skill
    assert '新稿默认不带主持人姓名' in doc
    assert '目前未找到可追溯原始用户指令' in doc


@pytest.mark.parametrize('fmt,order,expected', [
    ('single_topic', '', 'practitioner'),
    ('multi_item_briefing', '', 'Preview all stories'),
    ('multi_item_briefing', 'visual-first', 'locked visual lead'),
])
def test_research_handoff_and_format_routing(tmp_path, fmt, order, expected):
    (tmp_path/'research').mkdir()
    (tmp_path/'episode.json').write_text(json.dumps(dict(program_format=fmt, editorial_order=order)))
    path = tmp_path/'research/evidence.json'
    row = dict(id='a', url='https://example.org', summary='source observation', original_page_read=True)
    path.write_text(json.dumps({'sources': [row]}))
    job = json.loads(open(prepare(tmp_path)['assignment']).read())
    instructions = ' '.join(job['instructions'])
    assert job['evidence'] == {'a': row} and expected in instructions
    assert ('at least five' in instructions) == (fmt == 'multi_item_briefing')
    assert ('practitioner' in instructions) == (fmt == 'single_topic')
    row['original_page_read'] = False
    path.write_text(json.dumps({'sources': [row]}))
    with pytest.raises(ValueError):
        prepare(tmp_path)
