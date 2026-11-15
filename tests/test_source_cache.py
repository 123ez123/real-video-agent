import json
import shutil
import subprocess
from pathlib import Path

import pytest

from real_video_agent import episode
from real_video_agent.download_support import digest, write_json
from real_video_agent.source_cache import build_index


URL = 'https://www.youtube.com/watch?v=cache-fixture'


@pytest.fixture
def cached_source(tmp_path):
    tools = {name: shutil.which(name) for name in ('ffmpeg', 'ffprobe')}
    if not all(tools.values()):
        pytest.skip('FFmpeg/FFprobe needed for verified source cache fixture')
    origin = tmp_path/'explicit-public-root'/'prior-project'/'acquisition-000'
    origin.mkdir(parents=True)
    media = origin/'source.mp4'
    subprocess.run([tools['ffmpeg'], '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                    'testsrc2=size=160x90:rate=5', '-t', '1', '-c:v', 'libx264', str(media)],
                   check=True, capture_output=True)
    probe = json.loads(subprocess.run([tools['ffprobe'], '-v', 'error', '-show_streams', '-show_format',
                    '-of', 'json', str(media)], check=True, capture_output=True, text=True,
                    encoding='utf-8').stdout)
    decoded = subprocess.run([tools['ffmpeg'], '-nostdin', '-v', 'error', '-xerror', '-i', str(media),
                    '-map', '0:v', '-map', '0:a?', '-f', 'null', '-'], check=True, capture_output=True)
    (origin/'decode.log').write_bytes(decoded.stdout+decoded.stderr)
    write_json(origin/'probe.json', probe)
    write_json(origin/'source.info.json', {'id': 'cache-fixture', 'webpage_url': URL})
    record = {'schema': 'source-acquisition/v2', 'status': 'downloaded_and_decode_verified',
        'route': 'yt-dlp', 'requested_url': URL, 'page_url': 'https://example.org/article',
        'observed_author': 'Fixture author', 'observed_title': 'Fixture title', 'file': str(media),
        'sha256': digest(media), 'size_bytes': media.stat().st_size,
        'duration_seconds': float(probe['format']['duration']),
        'video_streams': [{k: s.get(k) for k in ('codec_name', 'width', 'height')}
                          for s in probe['streams'] if s['codec_type'] == 'video'],
        'decode': {'status': 'passed', 'returncode': 0, 'all_video_audio_streams': True, 'log': 'decode.log'},
        'extracted_metadata': {'upload_date': '20261115'}}
    write_json(origin/'attempt.json', record)
    index_path = tmp_path/'explicit-cache.json'
    build_index([tmp_path/'explicit-public-root'], index_path)
    return tmp_path, origin, record, index_path


def project_for(root, index, url=URL):
    project = root/'new-episode'
    (project/'research').mkdir(parents=True)
    write_json(project/'episode.json', {'source_cache_index': str(index)})
    write_json(project/'research/evidence.json', {'sources': [{
        'id': 'source-1', 'url': 'https://example.org/article', 'author': 'Fixture author',
        'title': 'Fixture title', 'kind': 'primary', 'summary': 'Evidence',
        'retrieved_at': '2026-11-15', 'tool_reference': 'fixture',
        'original_page_read': True, 'video_url': url}]})
    write_json(project/'research/selection.json', {'selected': {'source_ids': ['source-1']}})
    return project


def blocked_attempt(project, url):
    path = project/'acquisition-auto-old'; path.mkdir()
    write_json(path/'attempt.json', {'status': 'failed_or_blocked', 'requested_url': url,
                                     'failure_category': 'authentication_required'})


def test_explicit_exact_cache_import_reuses_verified_media_without_network(cached_source, monkeypatch):
    root, origin, record, index = cached_source
    project = project_for(root, index)
    blocked_attempt(project, URL)
    monkeypatch.setattr(episode.subprocess, 'run', lambda *a, **k: pytest.fail('network downloader invoked'))
    result = episode.acquire(project)
    assert len(result['imported']) == 1
    imported = project/'acquisition-import-cache-000'/'attempt.json'
    copied = json.loads(imported.read_text(encoding='utf-8'))
    assert copied['route'] == 'verified_local_import'
    assert copied['network_download_performed'] is False
    assert copied['origin_attempt']['sha256'] == digest(origin/'attempt.json')
    before = digest(Path(copied['file']))
    again = episode.acquire(project)
    assert again['imported'] == [] and digest(Path(copied['file'])) == before


def test_cache_candidate_changed_after_index_is_rejected_without_network(cached_source, monkeypatch):
    root, origin, record, index = cached_source
    project = project_for(root, index)
    blocked_attempt(project, URL)
    (origin/'source.mp4').write_bytes(b'tampered')
    monkeypatch.setattr(episode.subprocess, 'run', lambda *a, **k: pytest.fail('network downloader invoked'))
    result = episode.acquire(project)
    assert not result['imported']
    assert any('failed revalidation' in row['reason'] for row in result['skipped'])
    assert not list(project.glob('acquisition-import-cache-*'))


def test_cache_requires_exact_url_and_index_scans_only_explicit_roots(cached_source, monkeypatch):
    root, origin, record, index = cached_source
    other = root/'unselected-sibling'/'prior-project'/'acquisition-000'
    other.mkdir(parents=True)
    shutil.copy2(origin/'attempt.json', other/'attempt.json')
    (other/'attempt.json').write_text((other/'attempt.json').read_text(encoding='utf-8').replace(URL, URL+'-different'), encoding='utf-8')
    rebuilt = root/'rebuilt-index.json'
    data = build_index([root/'explicit-public-root'], rebuilt)
    assert data['entry_count'] == 1
    project = project_for(root, rebuilt, URL+'-different')
    blocked_attempt(project, URL+'-different')
    monkeypatch.setattr(episode.subprocess, 'run', lambda *a, **k: pytest.fail('network downloader invoked'))
    result = episode.acquire(project)
    assert not result['imported']
    assert not list(project.glob('acquisition-import-cache-*'))

