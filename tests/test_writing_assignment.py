import json
import pytest
from real_video_agent.writing_assignment import prepare


def test_actual_assignment_binds_sources_and_is_text_only(tmp_path):
    (tmp_path/'research').mkdir();(tmp_path/'episode.json').write_text('{"as_of_date":"2026-11-17"}')
    (tmp_path/'research/evidence.json').write_text(json.dumps({'x':{'url':'https://example.org','notes':'synthetic test, no real news'}}))
    result=prepare(tmp_path);job=json.loads((tmp_path/'flow/writing-assignment.json').read_text())
    assert result['autonomous_model_called'] is False and job['production_scope']=='script_only'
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
