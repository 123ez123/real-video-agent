from types import SimpleNamespace

import pytest

from real_video_agent import storage_budget


def test_180_second_render_is_rejected_with_5_2_gb_free(tmp_path, monkeypatch):
    monkeypatch.setattr(storage_budget.shutil, 'disk_usage',
                        lambda path: SimpleNamespace(free=5_200_000_000))
    with pytest.raises(ValueError, match='Insufficient render space') as exc:
        storage_budget.render_storage_check(tmp_path, 180)
    assert '9640000000' in str(exc.value)


def test_180_second_render_passes_when_d_drive_has_required_space(tmp_path, monkeypatch):
    monkeypatch.setattr(storage_budget.shutil, 'disk_usage',
                        lambda path: SimpleNamespace(free=10_000_000_000))
    report = storage_budget.render_storage_check(tmp_path, 180)
    assert report['passed'] is True
    assert report['required_bytes'] == 9_640_000_000
    assert report['free_bytes'] == 10_000_000_000


@pytest.mark.parametrize('duration', [0, -1, float('nan'), float('inf'), True, '180'])
def test_invalid_duration_is_rejected_before_disk_check(tmp_path, monkeypatch, duration):
    monkeypatch.setattr(storage_budget.shutil, 'disk_usage',
                        lambda path: pytest.fail('invalid duration must fail before disk access'))
    with pytest.raises(ValueError, match='Render duration must be positive and finite'):
        storage_budget.render_storage_check(tmp_path, duration)
