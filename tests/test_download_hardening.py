"""Offline fixtures test failure reporting, never real-channel availability."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/download-source-video/scripts'

def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def test_direct_html_is_classified_and_hashed(tmp_path):
    m = load('acquire')
    response = io.BytesIO(b'<!doctype html><html>Site Unavailable</html>')
    response.headers = {'Content-Type': 'text/html'}
    response.status = 200
    response.geturl = lambda: 'https://example.org/media'
    class Opener:
        def open(self, *a, **kw): return response
    argv = ['acquire', '--url', 'https://example.org/media', '--page', 'https://example.org/page',
            '--author', '中文作者', '--title', '中文标题', '--out', str(tmp_path / 'out'), '--direct']
    with patch.object(sys, 'argv', argv), patch.object(m.urllib.request, 'build_opener', return_value=Opener()), contextlib.redirect_stdout(io.StringIO()):
        assert m.main() == 1
    record = json.loads((tmp_path / 'out/attempt.json').read_text(encoding='utf-8'))
    assert record['failure_category'] == 'non_video_media_response'
    assert record['artifacts'][0]['size_bytes'] > 0
    assert len(record['artifacts'][0]['sha256']) == 64
    assert record['decode']['status'] == 'not_run'
    assert record['observed_title'] == '中文标题'

@pytest.mark.parametrize(('message','category'), [
    ('HTTP Error 567', 'access_restriction'),
    ('HTTP Error 403: Forbidden', 'access_restriction'),
    ('Sign in to confirm your age', 'authentication_required'),
    ('CERTIFICATE_VERIFY_FAILED', 'tls_verification'),
    ('Connection timed out', 'network_error'),
    ('No module named yt_dlp', 'tool_dependency'),
    ('DRM protected', 'drm_restricted'),
    ('Requested format is not available', 'format_selection'),
    ('some new extractor error', 'unknown_extractor_error'),
])
def test_classification_does_not_invent_a_root_cause(message, category):
    from real_video_agent.download_support import classify_failure
    assert classify_failure(RuntimeError(message), 'download') == category

def test_utf8_batch_without_utf8_environment(tmp_path):
    manifest = tmp_path / '中文清单.json'
    manifest.write_text(json.dumps([{'url':'https://example.org/video','page':'https://example.org/page',
                                    'author':'中文作者'}], ensure_ascii=False), encoding='utf-8')
    m = load('batch')
    with patch.object(sys, 'argv', ['batch', str(manifest), '--out', str(tmp_path/'out')]), patch.object(m.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, '', 'fixture')), contextlib.redirect_stdout(io.StringIO()):
        assert m.main() == 1
    assert json.loads((tmp_path/'out/manifest.json').read_text(encoding='utf-8'))[0]['author'] == '中文作者'


def test_resume_detects_tampered_file_without_retry(tmp_path):
    from real_video_agent.download_support import digest
    item = {'url':'https://example.org/video','page':'https://example.org/page','author':'fixture'}
    root=tmp_path/'out'; attempt=root/'000';attempt.mkdir(parents=True)
    media=attempt/'source.mp4';media.write_bytes(b'offline fixture original bytes')
    record={'status':'downloaded_and_decode_verified','requested_url':item['url'],'page_url':item['page'],
            'observed_author':item['author'],'file':str(media),'sha256':digest(media),'size_bytes':media.stat().st_size}
    (attempt/'attempt.json').write_text(json.dumps(record),encoding='utf-8')
    (root/'manifest.json').write_text(json.dumps([item],ensure_ascii=False,sort_keys=True),encoding='utf-8')
    manifest=tmp_path/'manifest.json';manifest.write_text(json.dumps([item]),encoding='utf-8')
    media.write_bytes(b'changed')
    m=load('batch')
    with patch.object(sys,'argv',['batch',str(manifest),'--out',str(root),'--resume']), patch.object(m.subprocess,'run') as run, contextlib.redirect_stdout(io.StringIO()):
        assert m.main()==1
        run.assert_not_called()
    assert json.loads((root/'summary.json').read_text(encoding='utf-8'))[0]['status']=='prior_file_missing_or_changed'
    assert json.loads((attempt/'attempt.json').read_text(encoding='utf-8'))==record


def test_restriction_stops_same_host_but_preserves_other_channel(tmp_path):
    items=[{'url':f'https://{host}/video{i}','page':f'https://{host}/page{i}','author':'fixture'}
           for i,host in enumerate(['example.org','example.org','other.example'])]
    manifest=tmp_path/'manifest.json';manifest.write_text(json.dumps(items),encoding='utf-8')
    calls=[]
    def run(cmd,**kwargs):
        target=Path(cmd[cmd.index('--out')+1]);target.mkdir()
        calls.append(cmd[cmd.index('--url')+1])
        (target/'attempt.json').write_text(json.dumps({'status':'failed_or_blocked','failure_category':'access_restriction'}),encoding='utf-8')
        return subprocess.CompletedProcess(cmd,1,'','HTTP Error 403')
    m=load('batch')
    with patch.object(sys,'argv',['batch',str(manifest),'--out',str(tmp_path/'out')]),patch.object(m.subprocess,'run',side_effect=run),contextlib.redirect_stdout(io.StringIO()):
        assert m.main()==1
    assert calls==[items[0]['url'],items[2]['url']]
    assert not (tmp_path/'out/001').exists()


def test_timeout_retains_partial_log(tmp_path):
    from real_video_agent.download_support import run_logged, classify_failure
    exc=subprocess.TimeoutExpired(['fixture'],1,output=b'partial output',stderr=b'partial error')
    with patch('real_video_agent.download_support.subprocess.run',side_effect=exc):
        with pytest.raises(subprocess.TimeoutExpired):run_logged(['fixture'],tmp_path/'log',1)
    assert 'partial error' in (tmp_path/'log').read_text(encoding='utf-8')
    assert classify_failure(exc,'download')=='timeout'


def test_unknown_height_format_has_bounded_preferred_fallback(tmp_path):
    m=load('acquire')
    assert m.format_selector(1080)=='bv*[height<=?1080]+ba/b[height<=?1080]'
    assert m.format_selector(None)=='bv*+ba/b'
    metadata={'id':'direct-file','title':'fixture','formats':[{'format_id':'mp4','ext':'mp4','height':None,'vcodec':None,'acodec':None}]}
    calls=[]
    def run_logged(cmd,logfile,timeout):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd,0,json.dumps(metadata),'')
    argv=['acquire','--url','https://example.org/direct.mp4','--page','https://example.org/page',
          '--author','fixture','--out',str(tmp_path/'out'),'--max-height','1080','--inspect-only']
    with patch.object(sys,'argv',argv),patch.object(m.shutil,'which',return_value='available'),patch.object(m,'run_logged',side_effect=run_logged),contextlib.redirect_stdout(io.StringIO()):
        assert m.main()==0
    record=json.loads((tmp_path/'out/attempt.json').read_text(encoding='utf-8'))
    assert record['status']=='metadata_inspected_not_downloaded'
    assert record['available_formats'][0]['height'] is None
    assert calls[0][calls[0].index('-f')+1]==m.format_selector(1080)


def test_yt_dlp_selector_caps_known_height_but_allows_unknown():
    from yt_dlp import YoutubeDL
    m=load('acquire')
    selector=YoutubeDL({'quiet':True}).build_format_selector(m.format_selector(1080))
    base={'ext':'mp4','vcodec':'avc1','acodec':'mp4a','format':'fixture'}
    ctx={'incomplete_formats':False,'has_merged_format':True}
    def selected(formats):
        return [row['format_id'] for row in selector({**ctx,'formats':formats})]
    assert selected([dict(base,format_id='2160',height=2160)])==[]
    assert selected([dict(base,format_id='unknown',height=None)])==['unknown']
    assert selected([dict(base,format_id='unknown',height=None),dict(base,format_id='720',height=720)])==['720']


def test_planner_bounds_and_deduplicates_without_download(tmp_path):
    candidates=[{'url':f'https://example.org/{i}','page':f'https://example.org/p{i}','author':'fixture'} for i in range(12)]
    source=tmp_path/'candidates.json';source.write_text(json.dumps(candidates+[candidates[0]]),encoding='utf-8')
    m=load('plan')
    with patch.object(sys,'argv',['plan',str(source),'--out',str(tmp_path/'plan')]),contextlib.redirect_stdout(io.StringIO()):
        assert m.main()==0
    plan=json.loads((tmp_path/'plan/plan.json').read_text(encoding='utf-8'))
    assert plan['duplicate_indices']==[12]
    assert [len(json.loads((tmp_path/'plan'/name).read_text(encoding='utf-8'))) for name in plan['batches']]==[10,2]


def test_report_does_not_leak_signed_url(tmp_path):
    root=tmp_path/'batch';attempt=root/'000';attempt.mkdir(parents=True)
    (root/'manifest.json').write_text(json.dumps([{'url':'https://example.org/media?token=secret','page':'https://example.org/page','author':'fixture'}]),encoding='utf-8')
    (attempt/'attempt.json').write_text(json.dumps({'status':'failed_or_blocked','requested_url':'https://example.org/media?token=secret','error':'secret'}),encoding='utf-8')
    report=load('report').build_report([root])
    assert 'secret' not in json.dumps(report)
    assert report['verified_and_unchanged']==0
