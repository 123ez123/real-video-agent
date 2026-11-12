"""Report Windows symlink capability limits as explicit skips, not fake passes."""
import os
from pathlib import Path
import tempfile
import pytest


@pytest.fixture(scope='session')
def windows_symlink_available():
    if os.name != 'nt': return True
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / 'target'
        target.touch()
        try:
            os.symlink(target, Path(directory) / 'link')
        except OSError as exc:
            if getattr(exc, 'winerror', None) == 1314: return False
            raise
    return True


@pytest.fixture(autouse=True)
def unavailable_windows_symlink(request, windows_symlink_available):
    if 'symlink' in request.node.name and not windows_symlink_available:
        pytest.skip('Windows account lacks symlink privilege; security case not exercised on this host')
