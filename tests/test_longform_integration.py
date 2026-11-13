import pytest

from real_video_agent import autopilot, editorial_workflow
from real_video_agent.episode import retry_after_tool_fix


def test_invalid_target_duration_does_not_create_or_mutate_project(tmp_path):
    project = tmp_path / 'invalid-target'
    with pytest.raises(ValueError, match='Target duration'):
        editorial_workflow.start(project, 'A topic', '2026-11-13',
                                 target_duration_seconds=181)
    assert not project.exists()


def test_valid_180_second_target_is_persisted(tmp_path):
    project = tmp_path / 'longform'
    editorial_workflow.start(project, 'A long topic', '2026-11-13',
                             max_duration_seconds=180,
                             target_duration_seconds=180)
    config = autopilot.read(project / 'episode.json')
    assert config['target_duration_seconds'] == 180
    assert config['max_duration_seconds'] == 180


@pytest.mark.parametrize('category,status', [
    ('authentication_required', 'failed_or_blocked'),
    ('access_restriction', 'failed_or_blocked'),
    ('canceled', 'failed_or_blocked'),
    ('network_error', 'failed_or_blocked'),
    ('tool_dependency', 'downloaded_and_decode_verified'),
])
def test_retry_policy_never_retries_restrictions_cancellation_network_or_success(category, status):
    attempt = {'failure_category': category, 'status': status,
               'implementation_sha256': 'old-implementation'}
    assert retry_after_tool_fix(attempt, 'new-implementation') is False


def test_retry_policy_does_not_retry_technical_failure_with_current_implementation():
    attempt = {'failure_category': 'format_selection', 'status': 'failed_or_blocked',
               'implementation_sha256': 'current'}
    assert retry_after_tool_fix(attempt, 'current') is False


def test_retry_policy_retries_old_format_selection_failure_after_tool_change():
    attempt = {'failure_category': 'format_selection', 'status': 'failed_or_blocked',
               'implementation_sha256': 'old'}
    assert retry_after_tool_fix(attempt, 'current') is True
