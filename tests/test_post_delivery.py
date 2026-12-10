"""Handoff protocol tests; byte fixtures are not real rendered/video review evidence."""
import pytest

from real_video_agent import autopilot, post_delivery
from real_video_agent.download_support import digest, write_json


def awaiting_review(root):
    state = autopilot.start(root, 'A fixture topic', '2026-11-15', model_review=False)
    out = root / 'rendered'
    out.mkdir()
    film = out / 'one-minute-final.mp4'
    film.write_bytes(b'video bytes fixture, not a playable film')
    sha = digest(film)
    write_json(out / 'qa.json', {'passed': True, 'sha256': sha})
    state.update(stage='render', pending=None, status='running')
    job = autopilot.request(root, state, 'review', {'sha256': sha})['pending']
    return job, sha


def approve(root):
    job, sha = awaiting_review(root)
    review = dict(sha256=sha, verdict='pass', claim_visual_match=True, source_labels=True,
                  screenshots_readable=True, narrative_complete=True, no_padding=True,
                  viewer_review=dict(watched_with_sound=True, opening_observation='00:01 opening fixture',
                      audiovisual_observation='00:02 audiovisual fixture',
                      logic_observation='00:03 logic fixture', ending_observation='00:04 ending fixture'))
    autopilot.submit(root, dict(job_id=job['id'], worker='active_agent', status='done',
                     summary='Protocol fixture approval, not actual viewing',
                     artifacts=['rendered/qa.json'], review=review))
    return autopilot.advance(root)


def test_successful_controller_handoff_is_disabled_idempotent_and_does_not_extend_production(tmp_path):
    state = approve(tmp_path)
    assert state['status'] == 'complete' and state['pending'] is None
    packet_path = tmp_path / state['post_delivery']['handoff']
    packet = post_delivery.read(packet_path)
    assert packet['video_sha256'] == digest(state['output'])
    assert packet['workers_enabled'] is False
    assert packet['publication_records'] == [] and packet['observation_schedule'] is None
    before = {str(p.relative_to(tmp_path)): digest(p) for p in tmp_path.rglob('*') if p.is_file()}
    assert post_delivery.reserve(tmp_path) == state['post_delivery']
    assert autopilot.advance(tmp_path) == state
    assert before == {str(p.relative_to(tmp_path)): digest(p) for p in tmp_path.rglob('*') if p.is_file()}


def test_technical_pass_without_editorial_acceptance_has_no_handoff(tmp_path):
    awaiting_review(tmp_path)
    with pytest.raises(ValueError, match='accepted completed'):
        post_delivery.reserve(tmp_path)
    assert not (tmp_path / 'post-delivery').exists()


def test_rejected_film_stays_in_repair_without_post_delivery_jobs(tmp_path):
    job, sha = awaiting_review(tmp_path)
    state = autopilot.submit(tmp_path, dict(job_id=job['id'], worker='active_agent', status='done',
        summary='Reject a specific mismatch', artifacts=['rendered/qa.json'],
        review={'sha256': sha, 'verdict': 'revise', 'issues': ['Wrong original shot']}))
    assert state['stage'] == 'repair'
    assert not (tmp_path / 'post-delivery').exists()


@pytest.mark.parametrize('changed', ['video', 'qa', 'review'])
def test_changed_accepted_artifact_cannot_refresh_or_overwrite_handoff(tmp_path, changed):
    state = approve(tmp_path)
    path = tmp_path / state['post_delivery']['handoff']
    original = path.read_bytes()
    if changed == 'video':
        (tmp_path / 'rendered/one-minute-final.mp4').write_bytes(b'different film')
    elif changed == 'qa':
        write_json(tmp_path / 'rendered/qa.json', {'passed': False, 'sha256': 'old'})
    else:
        result_path = next(p for p in (tmp_path / 'flow/jobs').glob('*-result.json'))
        result = post_delivery.read(result_path)
        result['review']['sha256'] = 'different film'
        write_json(result_path, result)
    with pytest.raises(ValueError, match='stale'):
        post_delivery.reserve(tmp_path)
    assert path.read_bytes() == original


def test_changed_source_inputs_do_not_silently_rebind_existing_package(tmp_path):
    state = approve(tmp_path)
    path = tmp_path / state['post_delivery']['handoff']
    original = path.read_bytes()
    write_json(tmp_path / 'brief.json', {'title': 'Unreviewed new title'})
    with pytest.raises(ValueError, match='preserve'):
        post_delivery.reserve(tmp_path)
    assert path.read_bytes() == original


def test_complete_flag_alone_cannot_create_a_package(tmp_path):
    awaiting_review(tmp_path)
    state = post_delivery.read(tmp_path / 'flow/state.json')
    state.update(stage='complete', status='complete', pending=None)
    write_json(tmp_path / 'flow/state.json', state)
    with pytest.raises(ValueError, match='recorded final review'):
        post_delivery.reserve(tmp_path)
    assert not (tmp_path / 'post-delivery').exists()
