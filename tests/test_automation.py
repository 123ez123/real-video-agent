"""Protocol tests; simulated decisions never attest human listening."""
import json
from pathlib import Path
import threading
from http.server import ThreadingHTTPServer
import urllib.error
import urllib.request

import pytest

from real_video_agent import automation as a
from real_video_agent import automation_dashboard as dashboard


@pytest.fixture
def runtime(tmp_path):
    a.initialize(tmp_path, tmp_path/'hub')
    return tmp_path


@pytest.mark.parametrize('bad', ['../outside', '/abs', 'a:b', '中文', '', 'x'*65])
def test_untrusted_subject_cannot_select_path(runtime, bad):
    with pytest.raises(ValueError):
        a.register(runtime, bad, 'test')


def test_duplicate_registration_preserves_first_request(runtime):
    a.register(runtime, 'one', 'original')
    with pytest.raises(ValueError): a.register(runtime, 'one', 'replacement')
    assert a.read(runtime/'jobs/one.json')['keywords'] == 'original'


def test_unregistered_event_is_rejected_without_triggering_hub_retry(runtime):
    for subject in ('not-registered','../escape'):
        result=a.work(runtime,{'events':[{'subject':subject}]})
        assert result.startswith('待处理') and not (runtime/'projects').exists()


def test_os_lock_excludes_second_writer_and_releases(runtime):
    with a.locked(runtime/'lock'):
        with pytest.raises(OSError):
            with a.locked(runtime/'lock'): pass
    with a.locked(runtime/'lock'): pass


def test_old_approval_does_not_approve_changed_inputs(runtime):
    row = a.register(runtime, 'one', 'test', mode='probe')
    old = a.decision(row, {'sha':'old'}, 'title', 'body', ['yes', 'no'])
    context = {'answers': [{'about': old['about'], 'choice': 0, 'by':'fixture-owner'}]}
    result = a.wait_for(runtime, row, context, {'sha':'new'}, 'title', 'body')
    assert '```agent-autoloop' in result
    assert a.read(runtime/'jobs/one.json')['status'] == 'waiting_user'


def test_committed_decision_survives_restart_only_for_same_version(runtime):
    row=a.register(runtime,'one','test',mode='probe')
    binding={'sha':'current'};q=a.decision(row,binding,'t','b',['yes','no'])
    context={'answers':[{'about':q['about'],'choice':0,'by':'fixture-owner','card':42}]}
    assert a.wait_for(runtime,row,context,binding,'t','b') is None
    restored=a.read(runtime/'jobs/one.json')
    assert a.wait_for(runtime,restored,{},binding,'t','b') is None
    assert a.wait_for(runtime,restored,{}, {'sha':'new'},'t','b') is not None


def test_disabled_worker_cannot_be_enabled_by_click(runtime, monkeypatch):
    row = a.register(runtime, 'one', 'A familiar workflow')
    project = a.project_dir(runtime, 'one')
    def forbidden(*args, **kwargs): raise AssertionError('Model must not run')
    monkeypatch.setattr(a.subprocess, 'run', forbidden)
    a.production(runtime, row, {}, project)
    state = a.read(project/'flow/state.json')
    q = a.decision(row, {'job':state['pending']}, 'x', 'x', ['yes', 'no'])
    a.production(runtime, row, {'answers':[{'about':q['about'], 'choice':0}]}, project)
    assert a.read(project/'flow/state.json')['pending']['kind'] == 'research'
    assert row['calls'] == 0
    assert a.read(runtime/'jobs/one.json')['status'] == 'needs_attention'


def test_research_checkpoint_requires_downstream_schema_not_just_success_text(runtime):
    row = a.register(runtime, 'one', 'General topic', stop_after_job='research')
    project = a.project_dir(runtime, 'one')
    a.production(runtime, row, {}, project)
    assert 'review_type' not in a.read(project/'episode.json')
    a.write(project/'research/evidence.json', {'sources':[{'id':'s','type':'invented_schema'}]})
    a.write(project/'research/topic-candidates.json', {'candidates':[]})
    a.write(project/'flow/jobs/000-automation-result.json', {
        'job_id':'000','worker':'active_agent','status':'done','summary':'Claims research is finished',
        'artifacts':['research/evidence.json','research/topic-candidates.json']})
    a.work(runtime, {'events':[{'subject':'one'}]})
    row=a.read(runtime/'jobs/one.json')
    assert row['status']=='needs_attention'
    assert not (project/'voice').exists() and not (project/'rendered').exists()


def test_completed_probe_never_calls_render_again(runtime, monkeypatch):
    row = a.register(runtime, 'one', 'test', mode='probe')
    project = a.project_dir(runtime, 'one'); project.mkdir(parents=True)
    (project/'technical-probe.mp4').write_bytes(b'test fixture, not video')
    a.write(project/'probe-checkpoint.json', {'sha256': a.sha(project/'technical-probe.mp4')})
    a.save(runtime, row, 'done', status='probe_complete')
    monkeypatch.setattr(a, 'probe', lambda *args: pytest.fail('duplicate render'))
    assert '无重复执行' in a.work(runtime, {'events':[{'subject':'one'}]})
    (project/'technical-probe.mp4').write_bytes(b'changed')
    a.work(runtime, {'events':[{'subject':'one'}]})
    assert a.read(runtime/'jobs/one.json')['status'] == 'needs_attention'


def test_failed_stage_does_not_trigger_blind_hub_retries(runtime, monkeypatch):
    a.register(runtime, 'one', 'test', mode='probe')
    def fail(*args): raise FileNotFoundError('ffmpeg missing')
    monkeypatch.setattr(a, 'probe', fail)
    output = a.work(runtime, {'events':[{'subject':'one'}]})
    row = a.read(runtime/'jobs/one.json')
    assert row['status'] == 'needs_attention' and row['reason'] == 'dependency'
    assert not output.startswith('FAILED') and '```agent-autoloop' in output


def test_dashboard_serves_real_http_and_rejects_escape(runtime, monkeypatch):
    monkeypatch.setattr(a, 'hub', lambda *args, **kwargs: {'runs':[]})
    row = a.register(runtime, 'one', '<script>alert(1)</script>', mode='probe')
    project = a.project_dir(runtime, 'one'); project.mkdir(parents=True)
    (project/'note.txt').write_text('abcdef')
    a.save(runtime, row, 'ready', artifacts=['note.txt'])
    server = ThreadingHTTPServer(('127.0.0.1',0), dashboard.handler(runtime))
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    base = f'http://127.0.0.1:{server.server_port}'
    try:
        with urllib.request.urlopen(base) as response:
            assert response.status == 200 and b'app.js' in response.read()
        with urllib.request.urlopen(base+'/api/state') as response:
            body = json.load(response)
            assert body['jobs'][0]['keywords'].startswith('<script>')
            assert 'owner' not in json.dumps(body) and 'hub_home' not in json.dumps(body)
        req = urllib.request.Request(base+'/artifact?id=one&name=note.txt', headers={'Range':'bytes=1-3'})
        with urllib.request.urlopen(req) as response:
            assert response.status == 206 and response.read() == b'bcd'
        for path, headers, code in [('/artifact?id=one&name=../config.json', {},404),
                                     ('/', {'Host':'evil.example'},403),
                                     ('/', {'Sec-Fetch-Site':'cross-site'},403)]:
            with pytest.raises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(urllib.request.Request(base+path, headers=headers))
            assert error.value.code == code
    finally:
        server.shutdown(); server.server_close(); thread.join()
