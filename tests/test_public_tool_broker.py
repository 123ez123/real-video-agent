import gzip
import socket
from email.message import Message
from pathlib import Path

import pytest

from real_video_agent import automation as a
from real_video_agent import public_tool_broker as broker


@pytest.fixture
def context(tmp_path, monkeypatch):
    root = tmp_path/'runtime'; a.initialize(root, tmp_path/'hub')
    cfg = a.config(root); cfg['public_tool_broker_enabled'] = True; a.write(root/'config.json', cfg)
    a.register(root, 'episode', 'isolated public capture', worker_mode='codex')
    project = a.project_dir(root, 'episode'); project.mkdir(parents=True)
    monkeypatch.setattr(broker.public_capture, 'public_url', lambda value: value if value.startswith('https://example.com') else (_ for _ in ()).throw(ValueError('nonpublic URL')))
    calls = []
    def capture(url, output, **kwargs):
        calls.append(url); output.mkdir(parents=True)
        (output/'page.png').write_bytes(b'isolated mock PNG')
        (output/'page-text.txt').write_text('Public page body', encoding='utf-8')
        report = {'success':True, 'status':'captured_pending_visual_review', 'screenshot':'page.png',
                  'http_status':200, 'title':'Public page', 'requested_url':url,
                  'text_file':'page-text.txt', 'text_sha256':a.sha(output/'page-text.txt')}
        a.write(output/'capture.json', report); return report
    monkeypatch.setattr(broker.public_capture, 'capture', capture)
    return root, project, calls


def request(project, identifier='first', **changes):
    value = dict(action='capture', url='https://example.com', output=f'flow/public-captures/{identifier}')
    value.update(changes); a.write(project/f'flow/public-tool-requests/{identifier}.json', value)


def test_capture_is_bound_reused_and_does_not_advance_controller(context):
    root, project, calls = context; request(project)
    before = a.sha(root/'jobs/episode.json')
    first = broker.process_request(root, 'episode', 'first')
    assert first['success'] and first['visual_review_required']
    assert len(first['artifacts']) == 3
    assert broker.process_request(root, 'episode', 'first') == first
    assert calls == ['https://example.com']
    assert a.sha(root/'jobs/episode.json') == before
    assert not (project/'flow/state.json').exists()


def test_changed_request_and_changed_evidence_are_not_reused(context):
    root, project, calls = context; request(project)
    broker.process_request(root, 'episode', 'first')
    request(project, url='https://example.com/changed')
    with pytest.raises(ValueError, match='different input'): broker.process_request(root, 'episode', 'first')
    request(project)
    (project/'flow/public-captures/first/page.png').write_bytes(b'tampered')
    with pytest.raises(ValueError, match='changed after'): broker.process_request(root, 'episode', 'first')
    assert len(calls) == 1


@pytest.mark.parametrize('changes', [dict(action='shell'), dict(headers={'Authorization':'forbidden'}),
    dict(output='../outside'), dict(output='flow/public-captures/other'), dict(url='http://127.0.0.1')])
def test_untrusted_requests_cannot_expand_tool_privilege(context, changes):
    root, project, calls = context; request(project, **changes)
    with pytest.raises(ValueError): broker.process_request(root, 'episode', 'first')
    assert not calls


@pytest.mark.parametrize('status', ['waiting_user','paused','needs_attention','complete','delivered'])
def test_human_gates_and_finished_projects_never_execute_tools(context, status):
    root, project, calls = context; request(project)
    row = a.read(root/'jobs/episode.json'); row['status'] = status; a.write(root/'jobs/episode.json', row)
    assert broker.tick(root) == [] and not calls


def test_interrupted_tool_attempt_is_not_automatically_replayed(context):
    root, project, calls = context; request(project)
    value = a.read(project/'flow/public-tool-requests/first.json')
    a.write(root/'public-tool-receipts/episode/first.json', {'status':'started','request_sha256':a.fingerprint(value)})
    result = broker.process_request(root, 'episode', 'first')
    assert result['status'] == 'interrupted_unknown' and not result['success'] and not calls


def test_unreceipted_output_and_disabled_broker_are_preserved(context):
    root, project, calls = context; request(project)
    existing = project/'flow/public-captures/first'; existing.mkdir(parents=True)
    with pytest.raises(ValueError, match='Unreceipted'): broker.process_request(root, 'episode', 'first')
    cfg = a.config(root); cfg['public_tool_broker_enabled'] = False; a.write(root/'config.json', cfg)
    assert broker.tick(root) == [] and existing.is_dir() and not calls


def test_unregistered_project_is_not_scanned(context):
    root, project, calls = context
    request(project.parent/'not-registered')
    assert broker.tick(root) == [] and not calls


def test_link_escape_rejected(tmp_path):
    project = tmp_path/'project'; project.mkdir(); outside = tmp_path/'outside'; outside.mkdir()
    try: (project/'flow').symlink_to(outside, target_is_directory=True)
    except OSError: pytest.skip('Symlinks unavailable on this Windows account')
    with pytest.raises(ValueError, match='links'): broker.contained(project, 'flow/anything')


def test_access_wall_receipt_is_a_failure(context, monkeypatch):
    root, project, calls = context; request(project)
    def wall(url, output, **kwargs):
        output.mkdir(parents=True); report = {'success':False, 'status':'access_restricted'}
        a.write(output/'capture.json', report); return report
    monkeypatch.setattr(broker.public_capture, 'capture', wall)
    result = broker.process_request(root, 'episode', 'first')
    assert not result['success'] and result['status'] == 'access_restricted'


@pytest.mark.parametrize('url', ['https://example.com/api/v1/agent/latest', 'https://aihot.news/private',
    'https://evil.aihot.news/api/v1/agent/latest', 'https://aihot.news/api/v1/agent/latest#fragment',
    'https://aihot.news/api/v1/agent/%2e%2e/private'])
def test_aihot_fetch_cannot_expand_allowlist(monkeypatch, url):
    monkeypatch.setattr(broker.public_capture, 'public_url', lambda value: value)
    with pytest.raises(ValueError, match='AIHOT fetch'): broker._aihot_url(url)


@pytest.mark.parametrize('proxied', [True, False])
def test_aihot_proxy_resolves_only_the_official_host(monkeypatch, proxied):
    def offline(*args, **kwargs):
        raise socket.gaierror('proxy-only network')
    monkeypatch.setattr(socket, 'getaddrinfo', offline)
    monkeypatch.setattr(broker.urllib.request, 'getproxies', lambda: {'https':'http://proxy:3128'})
    monkeypatch.setattr(broker.urllib.request, 'proxy_bypass', lambda host: not proxied)
    url = 'https://aihot.news/api/v1/agent/hot'
    if proxied:
        assert broker._aihot_url(url) == url
        with pytest.raises(ValueError):
            broker._aihot_url(url.replace('aihot.news', 'elsewhere.example'))
    else:
        with pytest.raises(socket.gaierror):
            broker._aihot_url(url)


def test_aihot_public_get_is_bound_and_requires_review(context, monkeypatch):
    root, project, calls = context
    monkeypatch.setattr(broker.public_capture, 'public_url', lambda value: value)
    class Response:
        url='https://aihot.news/api/v1/agent/latest?limit=1'; status=200
        headers = Message()
        headers['Content-Type'] = 'application/json'
        headers['Content-Encoding'] = 'gzip'
        def read(self, limit): assert limit == 2097153; return gzip.compress(b'{"items":[]}')
        def __enter__(self): return self
        def __exit__(self, *args): pass
    class Opener:
        def open(self, req, timeout):
            assert req.method == 'GET' and not req.has_header('Authorization')
            assert req.get_header('Accept-encoding') == 'gzip'
            return Response()
    monkeypatch.setattr(broker.urllib.request, 'build_opener', lambda *args: Opener())
    request(project, action='fetch_aihot', url=Response.url)
    result = broker.process_request(root, 'episode', 'first')
    assert result['success'] and result['source_review_required'] and not result['visual_review_required']
    assert result['action'] == 'fetch_aihot' and len(result['artifacts']) == 2 and not calls


def test_rejected_request_gets_visible_failure_and_budget_is_bounded(context):
    root, project, calls = context
    cfg = a.config(root); cfg['public_capture_max_requests_per_project'] = 1; a.write(root/'config.json', cfg)
    request(project, 'a'); request(project, 'b')
    result = broker.tick(root)
    assert result[0]['success'] and result[1]['status'] == 'request_rejected'
    assert a.read(project/'flow/public-tool-results/b.json')['success'] is False
    assert len(calls) == 1
    (project/'flow/public-tool-requests/a.json').unlink()
    with pytest.raises(ValueError, match='budget exceeded'):
        broker.process_request(root, 'episode', 'b')
    assert len(calls) == 1


def test_cached_reddit_captcha_is_reclassified_without_altering_original_evidence(context):
    root, project, calls = context; request(project)
    first = broker.process_request(root, 'episode', 'first')
    output = project/'flow/public-captures/first'
    body = ('Prove your humanity\n\nWe’re committed to safety and security. But not for bots. '
            'Complete the challenge below and let us know you’re a real person.\n\nReddit, Inc. © "2026".')
    (output/'page-text.txt').write_text(body, encoding='utf-8')
    report = a.read(output/'capture.json')
    report.update(http_status=200, title='Reddit - Prove your humanity', text_file='page-text.txt',
                  text_sha256=a.sha(output/'page-text.txt'), requested_url='https://example.com')
    a.write(output/'capture.json', report)
    first['artifacts'].update({'flow/public-captures/first/capture.json':a.sha(output/'capture.json'),
                              'flow/public-captures/first/page-text.txt':a.sha(output/'page-text.txt')})
    a.write(root/'public-tool-receipts/episode/first.json', first)
    before = dict(first['artifacts'])
    result = broker.process_request(root, 'episode', 'first')
    assert result['status'] == 'access_challenge' and result['success'] is False
    assert result['classification_correction']['original_status'] == 'captured_pending_visual_review'
    assert result['classification_correction']['original_success'] is True
    assert result['artifacts'] == before
    assert all(a.sha(project/path) == sha for path,sha in before.items())
    assert a.read(output/'capture.json')['success'] is True  # immutable historical evidence
    assert a.read(root/'public-tool-receipts/episode/first.json') == result
    assert a.read(project/'flow/public-tool-results/first.json') == result
    assert broker.process_request(root, 'episode', 'first') == result and len(calls) == 1


def test_cached_capture_reclassification_refuses_unbound_page_text(context):
    root, project, calls = context; request(project)
    result = broker.process_request(root, 'episode', 'first')
    private = root/'public-tool-receipts/episode/first.json'
    result['artifacts'].pop('flow/public-captures/first/page-text.txt')
    a.write(private, result)
    before = a.sha(private)
    with pytest.raises(ValueError, match='binding is invalid'):
        broker.process_request(root, 'episode', 'first')
    assert a.sha(private) == before and len(calls) == 1


def test_dom_candidate_links_are_hash_bound_broker_artifacts(context, monkeypatch):
    root, project, calls = context; request(project)
    original = broker.public_capture.capture
    def with_links(url, output, **kwargs):
        report = original(url, output, **kwargs)
        a.write(output/'page-links.json', {'schema':'public-dom-link-candidates/v1',
                'status':'candidate-not-verified','media':[{'url':'https://example.com/observed.mp4'}]})
        report.update(links_file='page-links.json',links_sha256=a.sha(output/'page-links.json'))
        a.write(output/'capture.json',report); return report
    monkeypatch.setattr(broker.public_capture,'capture',with_links)
    result = broker.process_request(root,'episode','first')
    relative = 'flow/public-captures/first/page-links.json'
    assert result['artifacts'][relative] == a.sha(project/relative)
    assert a.read(project/relative)['status'] == 'candidate-not-verified'
    (project/relative).write_text('tampered',encoding='utf-8')
    with pytest.raises(ValueError,match='changed after'):
        broker.process_request(root,'episode','first')


def media_request(project, source='downloads/source.mp4', sha='a'*64, timestamps=None):
    a.write(project/'flow/public-tool-requests/inspect.json', {'action':'inspect_media',
        'media_path':source, 'expected_sha256':sha, 'timestamps':timestamps if timestamps is not None else [0.1,0.6],
        'output':'flow/public-captures/inspect'})


def test_real_media_inspection_produces_bound_frames_without_touching_source(context):
    import shutil, subprocess
    from PIL import Image
    root, project, calls = context
    tools = {name:shutil.which(name) for name in ('ffmpeg','ffprobe')}
    if not all(tools.values()): pytest.skip('FFmpeg/FFprobe required for real local frame fixture')
    cfg = a.config(root); cfg['local_media_tools'] = tools; a.write(root/'config.json',cfg)
    source = project/'downloads/source.mp4'; source.parent.mkdir()
    subprocess.run([tools['ffmpeg'],'-nostdin','-v','error','-f','lavfi','-i',
        'testsrc2=size=160x90:rate=10','-t','1','-c:v','libx264','-y',str(source)],check=True,capture_output=True)
    original = a.sha(source), source.stat().st_mtime_ns
    media_request(project,sha=original[0])
    result = broker.process_request(root,'episode','inspect')
    assert result['success'] and result['status'] == 'inspected_pending_visual_review'
    assert result['visual_review_required'] and result['audio_review_performed'] is False
    assert (a.sha(source),source.stat().st_mtime_ns) == original and not calls
    report = a.read(project/'flow/public-captures/inspect/capture.json')
    assert report['input_sha256'] == original[0] and len(report['frames']) == 2
    assert report['timestamps'] == [0.1,0.6]
    assert len(result['artifacts']) == 4  # metadata, contact sheet and two frames
    for item in report['frames']:
        with Image.open(project/'flow/public-captures/inspect'/item['file']) as img:
            assert img.size == (640,360)
    assert broker.process_request(root,'episode','inspect') == result
    source.write_bytes(b'changed since inspection')
    with pytest.raises(ValueError,match='hash'):
        broker.process_request(root,'episode','inspect')


@pytest.mark.parametrize('timestamps', [[],list(range(17)),[-1],[float('inf')],[float('nan')],[True],[1,0],[1,1],[7201]])
def test_inspection_rejects_unbounded_or_invalid_timestamps(context, timestamps):
    root,project,calls = context
    value = {'action':'inspect_media','media_path':'downloads/source.mp4','expected_sha256':'a'*64,
             'timestamps':timestamps,'output':'flow/public-captures/inspect'}
    with pytest.raises(ValueError,match='timestamps'):
        broker._media_input(project,value)
    assert not calls


@pytest.mark.parametrize('source', ['../outside.mp4','https://example.com/video.mp4','file:///tmp/video.mp4','downloads/playlist.m3u8'])
def test_inspection_rejects_external_or_noncontainer_input(context,source):
    root,project,calls = context;media_request(project,source=source)
    with pytest.raises((ValueError,OSError)):
        broker.process_request(root,'episode','inspect')
    assert not calls


def test_inspection_reports_probe_failure_and_does_not_recognize_error_text_as_media(context):
    import shutil
    root,project,calls = context
    tools = {name:shutil.which(name) for name in ('ffmpeg','ffprobe')}
    if not all(tools.values()): pytest.skip('FFmpeg/FFprobe required')
    cfg=a.config(root);cfg['local_media_tools']=tools;a.write(root/'config.json',cfg)
    source=project/'downloads/error.mp4';source.parent.mkdir();source.write_text('<html>site unavailable</html>')
    media_request(project,source='downloads/error.mp4',sha=a.sha(source))
    result=broker.process_request(root,'episode','inspect')
    assert result['success'] is False and result['category'] == 'media_decode_error'
    assert a.read(project/'flow/public-captures/inspect/capture.json')['audio_review_performed'] is False


@pytest.mark.parametrize('duration,timestamps', [(8000,[0.1]),(1,[1.0])])
def test_inspection_enforces_measured_duration_before_extracting(context,monkeypatch,duration,timestamps):
    import subprocess
    root,project,calls = context
    source=project/'downloads/fixture.mp4';source.parent.mkdir();source.write_bytes(b'fixture; probe is mocked')
    media_request(project,source='downloads/fixture.mp4',sha=a.sha(source),timestamps=timestamps)
    cfg=a.config(root); cfg['local_media_tools']={'ffmpeg':str(source),'ffprobe':str(source)};a.write(root/'config.json',cfg)
    commands=[]
    def probe(args,**kwargs):
        commands.append(args)
        assert args[args.index('-protocol_whitelist')+1] == 'file'
        assert '-format_whitelist' in args and kwargs['timeout'] <= 20
        return subprocess.CompletedProcess(args,0,stdout=__import__('json').dumps({'format':{'duration':str(duration)},
            'streams':[{'codec_type':'video','width':100,'height':100}]}))
    monkeypatch.setattr(broker.subprocess,'run',probe)
    result=broker.process_request(root,'episode','inspect')
    assert result['success'] is False and result['category'] == 'media_validation' and len(commands)==1


def test_inspection_keeps_timeout_as_distinct_failure(context,monkeypatch):
    import subprocess
    root,project,calls = context
    source=project/'downloads/fixture.mp4';source.parent.mkdir();source.write_bytes(b'fixture')
    media_request(project,source='downloads/fixture.mp4',sha=a.sha(source))
    cfg=a.config(root);cfg['local_media_tools']={'ffmpeg':str(source),'ffprobe':str(source)};a.write(root/'config.json',cfg)
    def timeout(args,**kwargs): raise subprocess.TimeoutExpired(args,kwargs['timeout'])
    monkeypatch.setattr(broker.subprocess,'run',timeout)
    result=broker.process_request(root,'episode','inspect')
    assert not result['success'] and result['category']=='inspection_timeout'


@pytest.mark.parametrize('allow_download,timeout',[(False,False),(True,False),(False,True)])
def test_finite_transcription_uses_private_settings_and_never_approves_quotes(context,monkeypatch,allow_download,timeout):
    import json, subprocess
    from real_video_agent import background_worker
    root,project,calls=context
    source=project/'downloads/fixture.mp4';source.parent.mkdir();source.write_bytes(b'fixture media; tools mocked')
    cfg=a.config(root);cfg['local_media_tools']={'ffprobe':str(source)}
    cfg['source_transcription']={'model':'tiny.en','model_cache':str(project/'cache'),'allow_model_download':allow_download}
    a.write(root/'config.json',cfg)
    a.write(project/'flow/public-tool-requests/transcribe.json',{'action':'transcribe_media',
        'media_path':'downloads/fixture.mp4','expected_sha256':a.sha(source),'output':'flow/public-captures/transcribe'})
    seen={}
    def probe(args,**kwargs):
        assert '-protocol_whitelist' in args and kwargs['timeout']==20
        return subprocess.CompletedProcess(args,0,stdout=json.dumps({'format':{'duration':'3'},'streams':[{'codec_type':'audio'}]}))
    monkeypatch.setattr(broker.subprocess,'run',probe)
    class Process:
        def __init__(self,args,**kwargs): seen.update(args=args,kwargs=kwargs)
        def wait(self,timeout):
            assert 0 < timeout <= 300
            if globals_timeout: raise subprocess.TimeoutExpired(seen['args'],timeout)
            target=Path(seen['args'][seen['args'].index('--output')+1]);target.mkdir()
            (target/'transcript.txt').write_text('0.2 --> 1.0 Machine words',encoding='utf-8')
            a.write(target/'transcript.json',{'source':{'sha256':a.sha(source)},
                'transcription':{'segments':[{'start':.2,'end':1,'words':[{'start':.2,'end':1,'text':'Machine words'}]}]},
                'integrity':{'source_unchanged':True,'text_sha256':a.sha(target/'transcript.txt')},
                'review':{'listening_reviewed':False,'quotes_verified':False,'source_claims_approved':False}})
            return 0
    globals_timeout=timeout
    monkeypatch.setattr(broker.subprocess,'Popen',Process)
    class Tree:
        def attach(self,process): seen['contained']=True
        def close(self): seen['closed']=True
    monkeypatch.setattr(background_worker,'_ProcessTree',Tree)
    result=broker.process_request(root,'episode','transcribe')
    assert result['listening_reviewed'] is False and result['quotes_verified'] is False
    assert result['audio_review_performed'] is False and seen['contained'] and seen['closed']
    assert ('--allow-model-download' in seen['args']) is allow_download
    if not allow_download:
        assert seen['kwargs']['env']['HF_HUB_OFFLINE']=='1'
    if timeout:
        assert not result['success'] and result['category']=='transcription_timeout'
    else:
        assert result['status']=='transcribed_pending_quote_review' and result['success']
        assert len(result['artifacts'])==3
        assert any(name.endswith('/transcript.json') for name in result['artifacts'])


def test_transcription_request_cannot_choose_model_or_download_policy(context):
    root,project,calls=context
    a.write(project/'flow/public-tool-requests/transcribe.json',{'action':'transcribe_media',
        'media_path':'downloads/fixture.mp4','expected_sha256':'a'*64,'output':'flow/public-captures/transcribe',
        'model':'large','allow_model_download':True})
    with pytest.raises(ValueError,match='unsupported fields'):
        broker.process_request(root,'episode','transcribe')


@pytest.mark.parametrize('duration,streams',[(1801,[{'codec_type':'audio'}]),(5,[{'codec_type':'video'}])])
def test_transcription_rejects_long_or_silent_video_before_starting_model(context,monkeypatch,duration,streams):
    import json,subprocess
    root,project,calls=context
    source=project/'fixture.mp4';source.write_bytes(b'fixture')
    cfg=a.config(root);cfg['local_media_tools']={'ffprobe':str(source)}
    cfg['source_transcription']={'model_cache':str(project/'cache')};a.write(root/'config.json',cfg)
    a.write(project/'flow/public-tool-requests/transcribe.json',{'action':'transcribe_media',
        'media_path':'fixture.mp4','expected_sha256':a.sha(source),'output':'flow/public-captures/transcribe'})
    monkeypatch.setattr(broker.subprocess,'run',lambda args,**kw:subprocess.CompletedProcess(args,0,
        stdout=json.dumps({'format':{'duration':duration},'streams':streams})))
    def forbidden(*args,**kwargs): raise AssertionError('Model must not start for rejected input')
    monkeypatch.setattr(broker.subprocess,'Popen',forbidden)
    result=broker.process_request(root,'episode','transcribe')
    assert not result['success'] and result['category']=='transcription_validation'
