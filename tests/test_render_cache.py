import json
import shutil
import subprocess

import pytest

from real_video_agent.render_cache import cached_render
import real_video_agent.render_cache as cache_module


pytestmark = pytest.mark.skipif(
    not shutil.which('ffmpeg') or not shutil.which('ffprobe'),
    reason='render cache validation requires FFmpeg and ffprobe')


@pytest.fixture
def valid_clip(tmp_path):
    clip = tmp_path / 'fixture.mp4'
    subprocess.run([
        'ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i',
        'color=c=blue:s=64x64:r=10:d=0.6', '-an', '-c:v', 'libx264',
        '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', str(clip),
    ], check=True, capture_output=True)
    return clip


def copy_render(source, calls):
    def render(path):
        calls.append(path.name)
        shutil.copyfile(source, path)
    return render


def test_one_changed_segment_does_not_invalidate_neighbor(tmp_path, valid_clip):
    calls = []
    render = copy_render(valid_clip, calls)
    left = tmp_path / 'left.mp4'
    right = tmp_path / 'right.mp4'

    assert cached_render(left, {'command': ['render', 'left'], 'source': 'a'}, render)['cache_hit'] is False
    assert cached_render(right, {'command': ['render', 'right'], 'source': 'b'}, render)['cache_hit'] is False
    assert cached_render(left, {'source': 'a', 'command': ['render', 'left']}, render)['cache_hit'] is True
    assert cached_render(right, {'source': 'b', 'command': ['render', 'right']}, render)['cache_hit'] is True

    changed = cached_render(left, {'command': ['render', 'left'], 'source': 'a2'}, render)
    neighbor = cached_render(right, {'command': ['render', 'right'], 'source': 'b'}, render)
    assert changed['cache_hit'] is False
    assert neighbor['cache_hit'] is True
    assert calls == ['left.mp4', 'right.mp4', 'left.mp4']


def test_corrupt_output_or_sidecar_rerenders_and_failed_render_leaves_no_cache(tmp_path, valid_clip):
    calls = []
    render = copy_render(valid_clip, calls)
    output = tmp_path / 'segment.mp4'
    sidecar = output.with_name(output.name + '.render-cache.json')
    signature = {'command': ['ffmpeg', 'segment'], 'source_sha256': 'abc'}

    assert not cached_render(output, signature, render)['cache_hit']
    output.write_bytes(b'truncated/corrupt')
    assert not cached_render(output, signature, render)['cache_hit']

    sidecar.write_text('{broken json', encoding='utf-8')
    assert not cached_render(output, signature, render)['cache_hit']
    assert cached_render(output, signature, render)['cache_hit']
    assert len(calls) == 3
    assert json.loads(sidecar.read_text(encoding='utf-8'))['sha256']

    # Valid JSON of the wrong type/schema must be treated as a miss, not crash.
    sidecar.write_text('[]', encoding='utf-8')
    assert not cached_render(output, signature, render)['cache_hit']
    record = json.loads(sidecar.read_text(encoding='utf-8'))
    record['duration'] = 0
    sidecar.write_text(json.dumps(record), encoding='utf-8')
    assert not cached_render(output, signature, render)['cache_hit']

    def interrupted(path):
        path.write_bytes(b'partial render')
        raise RuntimeError('simulated interruption')

    with pytest.raises(RuntimeError, match='simulated interruption'):
        cached_render(output, {'command': ['changed']}, interrupted)
    assert not sidecar.exists()


def test_invalid_render_is_not_cached(tmp_path):
    output = tmp_path / 'bad.mp4'

    with pytest.raises((RuntimeError, ValueError)):
        cached_render(output, {'command': ['broken']}, lambda path: path.write_bytes(b'not video'))
    assert not output.with_name(output.name + '.render-cache.json').exists()


def test_cache_hit_checks_hash_and_sidecar_without_redecoding(tmp_path, valid_clip, monkeypatch):
    output = tmp_path / 'segment.mp4'
    signature = {'command': ['render']}
    cached_render(output, signature, lambda path: shutil.copyfile(valid_clip, path))
    monkeypatch.setattr(cache_module, '_validate_media',
                        lambda path: (_ for _ in ()).throw(AssertionError('hit must not decode')))
    hit = cached_render(output, signature, lambda path: pytest.fail('cache should hit'))
    assert hit['cache_hit'] is True


def test_signature_for_command_hashes_each_input_and_code_identity(tmp_path):
    from real_video_agent.render_cache import signature_for_command

    first = tmp_path / 'video.mp4'
    second = tmp_path / 'overlay.png'
    first.write_bytes(b'video input')
    second.write_bytes(b'overlay input')
    signature = signature_for_command(['ffmpeg', '-ss', 0.1, '-i', first.name, '-i', second.name,
                                       '-filter_complex', 'overlay', 'out.mp4'], cwd=tmp_path)
    assert [item['sha256'] for item in signature['inputs']] == [
        cache_module.digest(first), cache_module.digest(second)]
    assert set(signature['code_sha256']) == {
        'render_cache.py', 'minute_pipeline.py', 'editorial_design.py', 'closing_design.py', 'source_framing.py'}
    with pytest.raises(FileNotFoundError, match='after -i'):
        signature_for_command(['ffmpeg', '-i', 'missing.mp4'], cwd=tmp_path)
