"""Packaging tests use protocol fixtures, not real platform uploads or image review."""
import json

import pytest
from PIL import Image

from real_video_agent import autopilot, platform_packaging as packaging, post_delivery
from real_video_agent.download_support import digest, write_json


def accepted_project(root, profiles_path=None, platforms=None):
    autopilot.start(root, 'A fixture topic', '2026-11-15', model_review=False)
    (root / 'rendered').mkdir()
    film = root / 'rendered/one-minute-final.mp4'; film.write_bytes(b'fixture film')
    sha = digest(film)
    write_json(root / 'rendered/qa.json', {'passed': True, 'sha256': sha})
    state = post_delivery.read(root / 'flow/state.json')
    state.update(stage='complete', pending=None, status='complete', output='rendered/one-minute-final.mp4',
                 history=[{'event': 'tool_job_completed', 'kind': 'review', 'verdict': 'pass', 'job_id': 'review-1'}])
    (root / 'flow/jobs').mkdir(parents=True, exist_ok=True)
    write_json(root / 'flow/jobs/review-1-result.json', {'review': {'verdict': 'pass', 'sha256': sha}})
    write_json(root / 'flow/state.json', state)
    write_json(root / 'brief.json', {'beats': [{'text': 'A supported claim', 'source_ids': ['src1']}]})
    write_json(root / 'research/evidence.json', {'sources': [{'id': 'src1', 'url': 'https://example.com/source', 'title': 'Primary source'}]})
    return packaging.plan(root, ['youtube'] if platforms is None else platforms, profiles_path)


def populated(root, profiles_path=None, platforms=None):
    result = accepted_project(root, profiles_path, platforms)
    path = root / result['draft']
    draft = packaging.read(path)
    row = draft['platforms']['youtube']
    row.update(title_candidates=['Title one', 'Title two', 'Title three'], recommended_title='Title one',
               description='Description grounded in the selected source.', claim_ids=['beat-01'],
               source_ids=['src1'], source_links=[{'source_id': 'src1', 'url': 'https://example.com/source'}])
    image_path = root / 'covers/youtube.png'; image_path.parent.mkdir()
    # 1280x720 is valid 16:9 above the official 640px minimum; 4K is a recommendation.
    Image.new('RGB', (1280, 720), 'green').save(image_path, optimize=True)
    image_hash = digest(image_path)
    record_path = root / 'covers/generation.json'
    write_json(record_path, {'provider': 'builtin_imagegen', 'output_sha256': image_hash,
                             'prompt': 'Fixture generation record; not a real GPT call'})
    row['covers'] = [{'ratio': '16:9', 'path': 'covers/youtube.png', 'sha256': image_hash,
                      'generation': {'provider': 'builtin_imagegen', 'record_path': 'covers/generation.json',
                                     'record_sha256': digest(record_path)}}]
    write_json(path, draft)
    return path, draft


def test_plan_binds_reserved_film_and_never_calls_generator(tmp_path):
    result = accepted_project(tmp_path)
    assert result['draft_sha256'] == digest(tmp_path / result['draft'])
    draft = packaging.read(tmp_path / result['draft'])
    assert draft['platforms']['youtube']['profile']['specifications']['cover_bytes'].startswith('mobile')
    assert not draft['platforms']['youtube']['covers']
    assert draft['brand_rules']['palette'] == {'bright_green': '#d1fe17', 'deep_gray': '#101113', 'white': '#f1f2ed'}
    assert packaging.load_profiles()['youtube']['editorial_title_budget'] == 60
    assert {x['ratio'] for x in draft['platforms']['youtube']['generation_requests']} == {'16:9'}
    assert set(packaging.load_profiles()['douyin']['cover_variants']) == {'3:4', '4:3'}
    assert set(packaging.load_profiles()['xiaohongshu']['cover_variants']) == {'9:16', '3:4'}


def test_check_requires_three_copy_candidates_and_real_hash_bound_image(tmp_path):
    path, _ = populated(tmp_path)
    assert packaging.check(tmp_path)['valid'] is True
    draft = packaging.read(path); draft['platforms']['youtube']['title_candidates'].pop()
    write_json(path, draft)
    with pytest.raises(ValueError, match='exactly 3 titles'):
        packaging.check(tmp_path)


def test_check_rejects_changed_brand_or_platform_rules(tmp_path):
    path, draft = populated(tmp_path, platforms=['youtube', 'bilibili'])
    draft['brand_rules']['palette']['bright_green'] = '#00FF00'
    write_json(path, draft)
    with pytest.raises(ValueError, match='brand/truthfulness'):
        packaging.check(tmp_path)


def test_same_aspect_cover_and_generation_record_can_be_reused_with_independent_copy(tmp_path):
    path, draft = populated(tmp_path, platforms=['youtube', 'bilibili'])
    profiles = draft['profile_catalog']
    youtube = draft['platforms']['youtube']
    bili = {'profile': profiles['bilibili'], 'title_candidates': ['AI发生了什么？', '模型如何工作', '这项技术的边界'],
            'recommended_title': 'AI发生了什么？', 'description': youtube['description'],
            'claim_ids': ['beat-01'], 'source_ids': ['src1'], 'source_links': youtube['source_links'],
            'covers': [dict(youtube['covers'][0], ratio='16:9')],
            'editorial_rules': profiles['bilibili']['editorial_strategy'],
            'generation_requests': packaging._generation_requests(profiles['bilibili'])}
    image_path = tmp_path / 'covers/bilibili-4x3.png'
    Image.new('RGB', (720, 540), 'green').save(image_path, optimize=True)
    image_hash = digest(image_path)
    record_path = tmp_path / 'covers/bilibili-4x3.json'
    write_json(record_path, {'provider': 'builtin_imagegen', 'output_sha256': image_hash})
    bili['covers'].append({'ratio': '4:3', 'path': 'covers/bilibili-4x3.png', 'sha256': image_hash,
                           'generation': {'provider': 'builtin_imagegen', 'record_path': 'covers/bilibili-4x3.json',
                                          'record_sha256': digest(record_path)}})
    draft['platforms']['bilibili'] = bili
    write_json(path, draft)
    assert packaging.check(tmp_path)['valid'] is True
    assert draft['platforms']['youtube']['covers'][0]['path'] == bili['covers'][0]['path']
    assert draft['platforms']['youtube']['recommended_title'] != bili['recommended_title']


@pytest.mark.parametrize('mutation,match', [
    ('provider', 'builtin_imagegen'), ('image', 'hash mismatch'), ('unsupported_source', 'unsupported source_ids')])
def test_check_rejects_unverified_generation_changed_image_and_foreign_claim(tmp_path, mutation, match):
    path, draft = populated(tmp_path); row = draft['platforms']['youtube']
    if mutation == 'provider': row['covers'][0]['generation']['provider'] = 'invented'
    elif mutation == 'image': (tmp_path / 'covers/youtube.png').write_bytes(b'changed')
    else: row['source_ids'] = ['foreign']
    write_json(path, draft)
    with pytest.raises(ValueError, match=match): packaging.check(tmp_path)


def test_finalize_reuses_identical_complete_package(tmp_path):
    path, draft = populated(tmp_path); checked = packaging.check(tmp_path)
    (tmp_path / 'packaging').mkdir(exist_ok=True)
    write_json(tmp_path / 'packaging/review.json', {'verdict': 'pass', 'draft_sha256': checked['draft_sha256'],
        'image_hashes': [c['sha256'] for c in draft['platforms']['youtube']['covers']]})
    result = packaging.finalize(tmp_path)
    manifest = packaging.read(tmp_path / result['manifest'])
    assert manifest['published'] is False and manifest['platforms']['youtube']['recommended_title'] == 'Title one'
    before = {p.name: p.read_bytes() for p in (tmp_path / result['manifest']).parent.iterdir()}
    assert packaging.finalize(tmp_path) == result
    assert {p.name: p.read_bytes() for p in (tmp_path / result['manifest']).parent.iterdir()} == before


def test_finalize_refuses_corrupt_existing_package_without_overwriting(tmp_path):
    _, draft = populated(tmp_path); checked = packaging.check(tmp_path)
    (tmp_path / 'packaging').mkdir(exist_ok=True)
    write_json(tmp_path / 'packaging/review.json', {'verdict': 'pass', 'draft_sha256': checked['draft_sha256'],
        'image_hashes': [c['sha256'] for c in draft['platforms']['youtube']['covers']]})
    result = packaging.finalize(tmp_path)
    output = tmp_path / result['manifest']; original = output.read_bytes()
    (output.parent / 'youtube.json').write_text('{ damaged', encoding='utf-8')
    with pytest.raises(ValueError, match='existing final package'):
        packaging.finalize(tmp_path)
    assert output.read_bytes() == original


def test_finalize_refuses_a_partial_package_directory(tmp_path):
    _, draft = populated(tmp_path); checked = packaging.check(tmp_path)
    (tmp_path / 'packaging').mkdir(exist_ok=True)
    write_json(tmp_path / 'packaging/review.json', {'verdict': 'pass', 'draft_sha256': checked['draft_sha256'],
        'image_hashes': [c['sha256'] for c in draft['platforms']['youtube']['covers']]})
    output = tmp_path / f'post-delivery/{draft["video_sha256"]}/packaging/final'
    output.mkdir(parents=True)
    (output / 'youtube.txt').write_text('partial', encoding='utf-8')
    with pytest.raises(ValueError, match='existing final package'):
        packaging.finalize(tmp_path)
    assert (output / 'youtube.txt').read_text(encoding='utf-8') == 'partial'


def test_finalize_cleans_only_its_temporary_directory_if_atomic_rename_fails(tmp_path, monkeypatch):
    _, draft = populated(tmp_path); checked = packaging.check(tmp_path)
    (tmp_path / 'packaging').mkdir(exist_ok=True)
    write_json(tmp_path / 'packaging/review.json', {'verdict': 'pass', 'draft_sha256': checked['draft_sha256'],
        'image_hashes': [c['sha256'] for c in draft['platforms']['youtube']['covers']]})
    output = tmp_path / f'post-delivery/{draft["video_sha256"]}/packaging/final'
    def fail_rename(source, destination):
        raise OSError('fixture rename failure')
    monkeypatch.setattr(packaging.os, 'rename', fail_rename)
    with pytest.raises(OSError, match='fixture rename failure'):
        packaging.finalize(tmp_path)
    assert not output.exists()
    assert not list(output.parent.glob('.platform-final-*'))


def test_finalize_rejects_review_for_stale_draft(tmp_path):
    path, draft = populated(tmp_path); checked = packaging.check(tmp_path)
    (tmp_path / 'packaging').mkdir(exist_ok=True)
    write_json(tmp_path / 'packaging/review.json', {'verdict': 'pass', 'draft_sha256': 'stale',
        'image_hashes': [c['sha256'] for c in draft['platforms']['youtube']['covers']]})
    with pytest.raises(ValueError, match='bind current draft'):
        packaging.finalize(tmp_path)


def test_default_profile_change_marks_existing_draft_stale(tmp_path, monkeypatch):
    profile_path = tmp_path / 'profiles.json'
    profile_path.write_bytes(packaging.DEFAULT_PROFILES.read_bytes())
    monkeypatch.setattr(packaging, 'DEFAULT_PROFILES', profile_path)
    accepted_project(tmp_path)
    profiles = packaging.read(profile_path); profiles['platforms']['youtube']['editorial_title_budget'] = 59
    write_json(profile_path, profiles)
    with pytest.raises(ValueError, match='profile.*stale'):
        packaging.check(tmp_path)
    with pytest.raises(ValueError, match='profile.*stale|stale.*profile'):
        packaging.plan(tmp_path, ['youtube'])


def test_custom_profile_snapshot_is_portable_and_optional_live_check_detects_change(tmp_path):
    profile_path = tmp_path / 'external-profiles.json'
    profile_path.write_bytes(packaging.DEFAULT_PROFILES.read_bytes())
    path, _ = populated(tmp_path, profile_path)
    snapshot = tmp_path / 'packaging/profile-snapshot.json'
    assert snapshot.is_file()
    assert packaging.check(tmp_path)['valid'] is True
    profiles = packaging.read(profile_path); profiles['platforms']['youtube']['editorial_title_budget'] = 59
    write_json(profile_path, profiles)
    with pytest.raises(ValueError, match='profile.*stale'):
        packaging.check(tmp_path, profile_path)


def test_plan_persists_requested_subset_as_create_once_record(tmp_path):
    result = accepted_project(tmp_path, platforms=['youtube'])
    draft = packaging.read(tmp_path / result['draft'])
    record = packaging.read(tmp_path / 'packaging/plan-record.json')
    assert draft['requested_platforms'] == ['youtube']
    assert record['requested_platforms'] == ['youtube']
    assert draft['plan_record_sha256'] == digest(tmp_path / 'packaging/plan-record.json')


def test_check_rejects_deleted_platform_from_planned_set(tmp_path):
    result = accepted_project(tmp_path, platforms=['youtube', 'bilibili'])
    path = tmp_path / result['draft']; draft = packaging.read(path)
    del draft['platforms']['bilibili']
    write_json(path, draft)
    with pytest.raises(ValueError, match='planned platform set'):
        packaging.check(tmp_path)


def test_check_rejects_editing_requested_set_with_deleted_platform(tmp_path):
    result = accepted_project(tmp_path, platforms=['youtube', 'bilibili'])
    path = tmp_path / result['draft']; draft = packaging.read(path)
    del draft['platforms']['bilibili']
    draft['requested_platforms'] = ['youtube']
    write_json(path, draft)
    with pytest.raises(ValueError, match='plan record'):
        packaging.check(tmp_path)


def test_plan_rejects_empty_requested_platform_set(tmp_path):
    accepted_project(tmp_path)
    with pytest.raises(ValueError, match='Unknown or duplicate target platform'):
        packaging.plan(tmp_path, [])
