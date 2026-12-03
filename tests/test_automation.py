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


def test_private_project_location_preserves_default_and_rejects_bad_location(runtime, tmp_path):
    cfg = a.read(runtime/'config.json')
    cfg['project_locations'] = {'one': str(tmp_path/'large-volume'/'one')}
    a.write(runtime/'config.json', cfg)
    assert a.project_dir(runtime, 'one') == tmp_path/'large-volume'/'one'
    assert a.project_dir(runtime, 'two') == runtime/'projects'/'two'
    for invalid in ('relative/one', str(tmp_path/'wrong-id')):
        cfg['project_locations']['one'] = invalid
        a.write(runtime/'config.json', cfg)
        with pytest.raises(ValueError, match='absolute and retain episode ID'):
            a.project_dir(runtime, 'one')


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


@pytest.mark.parametrize('options', [
    {'worker_mode': 'unknown'}, {'target_duration_seconds': 20},
    {'target_duration_seconds': 120, 'max_duration_seconds': 90},
    {'max_duration_seconds': float('nan')}, {'max_duration_seconds': True},
])
def test_host_registration_rejects_invalid_configuration(runtime, options):
    with pytest.raises(ValueError):
        a.register(runtime, 'one', 'topic', **options)
    assert not (runtime/'jobs/one.json').exists()


def host_job(runtime):
    row = a.register(runtime, 'one', 'a new real topic', worker_mode='host',
                     target_duration_seconds=60, max_duration_seconds=90)
    project = a.project_dir(runtime, 'one')
    a.production(runtime, row, {}, project)
    job = a.read(project/'flow/state.json')['pending']
    (project/'research/host-notes.txt').write_text('Fixture artifact, not real research', encoding='utf-8')
    result = dict(job_id=job['id'], worker='active_agent', status='done',
                  summary='Protocol fixture only', artifacts=['research/host-notes.txt'])
    path = project/'flow/host-result.json'; a.write(path, result)
    return project, path


def test_host_mode_dispatches_real_job_without_cli_or_budget(runtime, monkeypatch):
    monkeypatch.setattr(a.subprocess, 'run', lambda *args, **kwargs: pytest.fail('Host mode must not call CLI'))
    project, _ = host_job(runtime)
    row = a.read(runtime/'jobs/one.json')
    assert row['status'] == 'awaiting_host_tools' and row['calls'] == 0
    episode = a.read(project/'episode.json')
    assert episode['target_duration_seconds'] == 60 and episode['max_duration_seconds'] == 90
    request = a.read(project/'flow/host-request.json')
    assert request['job']['kind'] == 'research'
    assert request['job_sha256'] == a.fingerprint(a.read(project/'flow/state.json')['pending'])


def test_host_submit_uses_controller_and_rejects_repeat(runtime, monkeypatch):
    project, result = host_job(runtime)
    emitted = []
    def send(root, episode_id, event_id):
        with a.locked(root/'locks'/f'{episode_id}.lock'):  # Sender never blocks immediate hub worker.
            emitted.append(event_id)
        return {'accepted': True}
    monkeypatch.setattr(a, 'emit', send)
    response = a.submit_host(runtime, 'one', result)
    assert response['accepted'] and response['dispatched'] and len(emitted) == 1
    state = a.read(project/'flow/state.json')
    assert state['pending'] is None and state['stage'] == 'select'
    assert a.read(project/'flow/jobs/000-result.json')['artifact_sha256']
    with pytest.raises(ValueError): a.submit_host(runtime, 'one', result)
    assert len(emitted) == 1


def test_failed_host_dispatch_replays_same_event_without_resubmission(runtime, monkeypatch):
    project, result = host_job(runtime)
    event_ids = []
    def unavailable(root, episode_id, event_id):
        event_ids.append(event_id)
        raise ConnectionError('test hub offline')
    monkeypatch.setattr(a, 'emit', unavailable)
    with pytest.raises(ConnectionError): a.submit_host(runtime, 'one', result)
    recorded = a.sha(project/'flow/jobs/000-result.json')
    assert a.read(runtime/'jobs/one.json')['reason'] == 'host_dispatch_failed'
    monkeypatch.setattr(a, 'emit', lambda root, eid, event: event_ids.append(event) or {'accepted': True})
    assert a.dispatch_host(runtime, 'one')['dispatched']
    assert event_ids[0] == event_ids[1]
    assert a.sha(project/'flow/jobs/000-result.json') == recorded
    assert a.read(runtime/'jobs/one.json')['calls'] == 0


def test_host_submit_rejects_stale_request_and_human_audio_gate(runtime):
    project, result = host_job(runtime)
    state = a.read(project/'flow/state.json')
    original = state['pending'].copy()
    state['pending'] = {**original, 'payload': {'changed': True}}
    a.write(project/'flow/state.json', state)
    with pytest.raises(ValueError, match='stale'): a.submit_host(runtime, 'one', result)
    state['pending'] = {**original, 'kind': 'audio_review'}
    a.write(project/'flow/state.json', state)
    with pytest.raises(ValueError, match='Feishu'): a.submit_host(runtime, 'one', result)
    assert not (project/'flow/jobs/000-result.json').exists()


def research_closure_fixture(runtime, *, scoped=True):
    row = a.register(runtime, 'research', 'Research, including a negative finding', worker_mode='host',
                     stop_after_job='research' if scoped else None)
    project = a.project_dir(runtime, 'research'); a.production(runtime, row, {}, project)
    source = dict(id='primary', url='https://example.org/original', author='Fixture author',
                  title='Fixture primary page', kind='primary', summary='No video provided in fixture',
                  retrieved_at='2026-11-15', tool_reference='test fixture only', original_page_read=True)
    a.write(project/'research/evidence.json', {'sources': [source]})
    pitch = dict(verdict='produce', audience='test viewers', stakes='missing demonstration',
                 payoff='learn which evidence is missing', first_question='Is there a demonstration?',
                 source_id='primary')
    a.write(project/'research/topic-candidates.json', {'candidates': [
        {'id':'topic', 'source_ids':['primary'], 'viewer_pitch':pitch}]})
    report = project/'research/research-conclusion.json'
    a.write(report, dict(schema='research-conclusion/v1', video_ready=False,
        conclusion='The research fixture cannot substantiate a video demonstration.',
        unresolved_gaps=['No verified original demonstration video'], source_ids=['primary'],
        source_sha256={'primary':a.fingerprint(source)}, evidence_sha256=a.sha(project/'research/evidence.json')))
    result = project/'flow/closure-result.json'
    a.write(result, dict(job_id='000', worker='active_agent', status='done', summary='Scoped research finding',
                         artifacts=['research/evidence.json', 'research/research-conclusion.json']))
    return project, result, report


def test_negative_research_can_close_only_explicit_scope_preserving_film_gate(runtime):
    from real_video_agent.episode import select
    project, result, report = research_closure_fixture(runtime)
    row = a.read(runtime/'jobs/research.json'); row['calls'] = 2; a.write(runtime/'jobs/research.json', row)
    with pytest.raises(ValueError, match='Insufficient evidence'): select(project)
    closed = a.close_research(runtime, 'research', result, report)
    assert closed['status'] == 'research_complete_with_gaps' and closed['video_ready'] is False
    assert a.read(runtime/'jobs/research.json')['calls'] == 2
    assert not (project/'voice').exists() and not (project/'rendered').exists()
    assert '无重复执行' in a.work(runtime, {'events':[{'subject':'research'}]})
    with pytest.raises(ValueError, match='Insufficient evidence'): select(project)
    changed = a.read(report); changed['conclusion'] = 'Changed finding'; a.write(report, changed)
    a.work(runtime, {'events':[{'subject':'research'}]})
    assert a.read(runtime/'jobs/research.json')['status'] == 'needs_attention'


def test_research_closure_never_closes_normal_film_task(runtime):
    project, result, report = research_closure_fixture(runtime, scoped=False)
    with pytest.raises(ValueError, match='research-only'):
        a.close_research(runtime, 'research', result, report)
    assert a.read(project/'flow/state.json')['pending']['kind'] == 'research'


def test_research_closure_rejects_stale_or_missing_source_evidence(runtime):
    project, result, report = research_closure_fixture(runtime)
    evidence = a.read(project/'research/evidence.json'); evidence['sources'][0]['summary'] = 'Changed'
    a.write(project/'research/evidence.json', evidence)
    with pytest.raises(ValueError, match='hash is stale'):
        a.close_research(runtime, 'research', result, report)
    evidence['sources'][0].pop('author'); a.write(project/'research/evidence.json', evidence)
    with pytest.raises(ValueError, match='author'):
        a.close_research(runtime, 'research', result, report)
    assert a.read(project/'flow/state.json')['pending']['kind'] == 'research'


def test_research_closure_crash_never_advances_to_film(runtime, monkeypatch):
    from real_video_agent import autopilot
    project, result, report = research_closure_fixture(runtime)
    save = a.save
    def crash_after_submit(root, row, action, **changes):
        if changes.get('status') == 'research_complete_with_gaps':
            raise OSError('simulated process failure after controller acceptance')
        return save(root, row, action, **changes)
    monkeypatch.setattr(a, 'save', crash_after_submit)
    with pytest.raises(OSError): a.close_research(runtime, 'research', result, report)
    assert a.read(project/'flow/state.json')['pending'] is None
    monkeypatch.setattr(a, 'save', save)
    monkeypatch.setattr(autopilot, 'advance', lambda *args: pytest.fail('Research closure must not advance production'))
    assert '恢复调研结项' in a.work(runtime, {'events':[{'subject':'research'}]})
    assert a.read(runtime/'jobs/research.json')['status'] == 'research_complete_with_gaps'


def package_fixture(runtime, *, enabled=True):
    from PIL import Image
    from real_video_agent import platform_packaging as packaging
    from real_video_agent.download_support import digest
    row = a.register(runtime, 'package', 'Protocol fixture only', worker_mode='host', platform_packaging=enabled)
    if not enabled:
        a.write(runtime/'hub/config.json',{'channels':{'feishu':{'user':'fixture-owner'}}})
    project = a.project_dir(runtime, 'package')
    from test_platform_packaging import accepted_project
    plan = accepted_project(project, platforms=list(packaging.load_profiles()))
    path = project / plan['draft']
    draft = packaging.read(path)
    dimensions = {}
    for item in draft['platforms'].values():
        for ratio, spec in item['profile']['cover_variants'].items():
            minimum = tuple(spec['minimum'])
            dimensions[ratio] = tuple(max(current, required) for current, required in
                                      zip(dimensions.get(ratio, (0, 0)), minimum))
    shared_covers = {}
    for ratio, size in dimensions.items():
        cover_name = 'youtube.png' if ratio == '16:9' else f'shared-{ratio.replace(":", "x")}.png'
        cover_path = project / 'covers' / cover_name
        cover_path.parent.mkdir(parents=True, exist_ok=True)
        Image.new('RGB', size, 'green').save(cover_path)
        image_hash = digest(cover_path)
        record_path = project / f'covers/generation-{ratio.replace(":", "x")}.json'
        a.write(record_path, {'provider': 'builtin_imagegen', 'output_sha256': image_hash,
                              'prompt': 'Protocol fixture only; not a real generation'})
        shared_covers[ratio] = {'ratio': ratio, 'path': cover_path.relative_to(project).as_posix(),
                                'sha256': image_hash,
                                'generation': {'provider': 'builtin_imagegen',
                                               'record_path': record_path.relative_to(project).as_posix(),
                                               'record_sha256': digest(record_path)}}
    for platform, item in draft['platforms'].items():
        item.update(title_candidates=[f'{platform} 标题一', f'{platform} 标题二', f'{platform} 标题三'],
                    recommended_title=f'{platform} 标题一',
                    description='说明视频主题与适用边界。来源：https://example.com/source',
                    claim_ids=['beat-01'], source_ids=['src1'],
                    source_links=[{'source_id': 'src1', 'url': 'https://example.com/source'}])
        item['covers'] = [shared_covers[ratio] for ratio in item['profile']['cover_variants']]
    a.write(path, draft)
    draft = packaging.read(path)
    a.write(project/'packaging/review.json', dict(verdict='pass', draft_sha256=a.sha(path),
        image_hashes=[c['sha256'] for platform in draft['platforms'].values() for c in platform['covers']]))
    final = packaging.finalize(project)
    a.production(runtime, row, {}, project)
    return project, row, final


def test_optional_packaging_waits_for_actual_host_package_not_image_api(runtime, monkeypatch):
    monkeypatch.setattr(a.subprocess, 'run', lambda *args, **kwargs: pytest.fail('Packaging must not call a model API'))
    project, row, _ = package_fixture(runtime)
    assert row['status'] == 'awaiting_host_tools' and row['stage'] == 'platform_packaging'
    assert a.read(project/'flow/platform-request.json')['published'] is False
    assert set(row['artifacts']) == {'rendered/one-minute-final.mp4','packaging/draft.json','flow/platform-request.json'}


@pytest.fixture
def fixture_video_preview(monkeypatch):
    # Protocol-only film fixtures contain dummy MP4 bytes; real extraction is
    # tested independently in test_automation_media with an encoded video.
    def preview(project, sha):
        path=project/'rendered/fixture-preview.png'
        if not path.exists(): path.write_bytes(b'fixture preview')
        return path.relative_to(project).as_posix(), a.sha(path)
    monkeypatch.setattr('real_video_agent.automation_media.video_preview',preview)


@pytest.mark.usefixtures("fixture_video_preview")
def test_default_completion_does_not_enable_packaging(runtime):
    _, row, _ = package_fixture(runtime, enabled=False)
    assert row['status'] == 'waiting_user' and row.get('package_binding') is None
    assert row['stage']=='delivery_confirmation' and row['video_binding']['published'] is False


@pytest.mark.usefixtures("fixture_video_preview")
def test_video_only_acceptance_requires_current_owner_and_rechecks_terminal_version(runtime):
    project,row,_=package_fixture(runtime,enabled=False)
    question=a.decision(row,{'video':row['video_binding']},'','',[])
    stale={'about':'package:old-version','choice':0,'by':'fixture-owner'}
    a.production(runtime,row,{'answers':[stale]},project)
    assert row['status']=='waiting_user'
    with pytest.raises(ValueError,match='authenticated owner'):
        a.production(runtime,row,{'answers':[{'about':question['about'],'choice':0,'by':'other-user'}]},project)
    a.work(runtime,{'answers':[{'about':question['about'],'choice':0,'by':'fixture-owner'}]})
    assert a.read(runtime/'jobs/package.json')['status']=='delivered'
    assert '无重复执行' in a.work(runtime,{'events':[{'subject':'package'}]})
    review=project/'flow/jobs/review-1-result.json'
    changed=a.read(review);changed['review']['verdict']='revise';a.write(review,changed)
    a.work(runtime,{'events':[{'subject':'package'}]})
    assert a.read(runtime/'jobs/package.json')['status']=='needs_attention'


@pytest.mark.usefixtures("fixture_video_preview")
def test_video_only_feedback_binds_video_and_preserves_audio_on_visual_rework(runtime,monkeypatch):
    from real_video_agent import automation_rework
    project,row,_=package_fixture(runtime,enabled=False)
    voice=project/'voice/narration.wav';voice.parent.mkdir(exist_ok=True);voice.write_bytes(b'fixture approved voice')
    before=a.sha(voice)
    monkeypatch.setattr('real_video_agent.editorial_gates.audio_packet',lambda _: {'sha256':before,'inputs':{'voice/narration.wav':before}})
    cfg=a.read(runtime/'config.json');cfg['feedback_enabled']=True;a.write(runtime/'config.json',cfg)
    binding={'video':row['video_binding']};q=a.decision(row,binding,'','',[])
    response=a.wait_for(runtime,row,{'answers':[{'about':q['about'],'choice':1,'by':'fixture-owner','text':'配音不用改，只改字幕大小'}]},
        binding,'请验收','当前视频',['接受','修改'],feedback_source='video')
    assert response and row['status']=='feedback_queued'
    plan=a.read(project/row['feedback_pending']['path'])
    assert plan['source_type']=='video' and plan['scopes']==['visual']
    assert plan['bound_versions']['input_snapshot']['audio']['sha256']==before
    assert automation_rework.apply(runtime,row,project)
    assert a.sha(voice)==before
    assert a.read(project/'flow/state.json')['stage']=='repair'
    assert row['feedback_active']['scopes']==['visual']


def test_interrupted_video_completion_still_reaches_enabled_packaging(runtime):
    _, row, _ = package_fixture(runtime)
    a.save(runtime, row, 'Simulated boundary before packaging plan', status='complete', stage='complete')
    a.work(runtime, {'events':[{'subject':'package'}]})
    restored = a.read(runtime/'jobs/package.json')
    assert restored['status'] == 'awaiting_host_tools' and restored['stage'] == 'platform_packaging'


@pytest.mark.usefixtures("fixture_video_preview")
def test_enable_packaging_only_for_unfinished_full_production(runtime):
    a.register(runtime, 'one', 'topic')
    assert a.enable_packaging(runtime, 'one')['platform_packaging']
    a.register(runtime, 'research', 'topic', stop_after_job='research')
    with pytest.raises(ValueError): a.enable_packaging(runtime, 'research')
    with pytest.raises(ValueError): a.register(runtime, 'probe', 'topic', mode='probe', platform_packaging=True)
    _, _, _ = package_fixture(runtime, enabled=False)
    with pytest.raises(ValueError): a.enable_packaging(runtime, 'package')


def test_platform_delivery_needs_current_user_decision_and_rechecks_artifacts(runtime, monkeypatch):
    project, _, _ = package_fixture(runtime)
    monkeypatch.setattr(a, 'emit', lambda *args: {'accepted':True})
    response = a.submit_package(runtime, 'package')
    assert response['accepted'] and response['dispatched']
    with pytest.raises(ValueError): a.submit_package(runtime, 'package')
    output = a.work(runtime, {'events':[{'subject':'package'}]})
    row = a.read(runtime/'jobs/package.json')
    assert '```agent-autoloop' in output and row['status'] == 'waiting_user'
    assert row['stage'] == 'delivery_confirmation'
    assert 'covers/generation.json' not in row['artifacts']
    assert 'covers/youtube.png' in row['artifacts']
    stale = a.decision(row, {'package':{'old':'version'}}, 'x', 'x', ['yes','no'])
    a.work(runtime, {'answers':[{'about':stale['about'],'choice':0,'by':'fixture-owner'}]})
    assert a.read(runtime/'jobs/package.json')['status'] == 'waiting_user'
    question = a.decision(row, {'package':row['package_binding']}, 'x', 'x', ['yes','no'])
    # This is an isolated protocol fixture, never evidence of actual user review.
    a.work(runtime, {'answers':[{'about':question['about'],'choice':0,'by':'fixture-owner'}]})
    assert a.read(runtime/'jobs/package.json')['status'] == 'delivered'
    assert '无重复执行' in a.work(runtime, {'events':[{'subject':'package'}]})
    (project/'covers/youtube.png').write_bytes(b'changed after delivery')
    a.work(runtime, {'events':[{'subject':'package'}]})
    assert a.read(runtime/'jobs/package.json')['status'] == 'needs_attention'


def test_package_user_pause_preserves_accepted_assets(runtime, monkeypatch):
    project, _, _ = package_fixture(runtime)
    monkeypatch.setattr(a, 'emit', lambda *args: {'accepted':True})
    a.submit_package(runtime, 'package')
    row = a.read(runtime/'jobs/package.json')
    question = a.decision(row, {'package':row['package_binding']}, 'x', 'x', ['yes','no'])
    a.work(runtime, {'answers':[{'about':question['about'],'choice':1,'by':'fixture-owner','text':'revise cover'}]})
    row = a.read(runtime/'jobs/package.json')
    assert row['status'] == 'paused' and row['reason'] == 'revise cover'
    assert a.verify_package(project, row)['published'] is False


def test_submit_package_rejects_changed_export_even_when_manifest_unchanged(runtime, monkeypatch):
    project, _, final = package_fixture(runtime)
    export = (project/final['manifest']).parent/'youtube.txt'
    export.write_text('An unsupported claim', encoding='utf-8')
    monkeypatch.setattr(a, 'emit', lambda *args: pytest.fail('Invalid package must not be dispatched'))
    with pytest.raises(ValueError, match='Exported platform text'): a.submit_package(runtime, 'package')
    assert a.read(runtime/'jobs/package.json').get('package_binding') is None


def test_board_shows_current_controller_stage_without_mutating_registry(runtime, monkeypatch):
    row = a.register(runtime, 'live', 'Current render topic')
    a.save(runtime, row, 'Bridge entered compile', status='running', stage='compile')
    # The configured location is authoritative, including after disk migration.
    project = runtime/'moved-projects/live'
    cfg = a.read(runtime/'config.json'); cfg['project_locations'] = {'live':str(project)}
    a.write(runtime/'config.json', cfg)
    flow_path = project/'flow/state.json'
    current = dict(schema='keyword-to-film/v1', keywords=row['keywords'], status='running', pending=None, stage='render')
    a.write(flow_path, current)
    monkeypatch.setattr(a, 'hub', lambda *args, **kwargs: {'runs':[]})
    before = {path:a.sha(path) for path in [runtime/'jobs/live.json', flow_path]}
    shown = dashboard.snapshot(runtime)['jobs'][0]
    assert shown['stage'] == 'render' and shown['status'] == 'running'
    assert shown['history'] == row['history'] and shown['action'] == row['action']
    assert {path:a.sha(path) for path in before} == before
    # Wrong project/schema and stale stopped/pending controller states cannot override.
    for patch in ({'keywords':'Unrelated old topic'}, {'schema':'unrelated/v1'},
                  {'status':'complete'}, {'stage':'stopped'}, {'pending':{'kind':'audio_review'}}):
        a.write(flow_path, {**current, **patch})
        assert dashboard.snapshot(runtime)['jobs'][0]['stage'] == 'compile'
    flow_path.write_text('{partial concurrent write', encoding='utf-8')
    assert dashboard.snapshot(runtime)['jobs'][0]['stage'] == 'compile'


@pytest.mark.parametrize('status', ['needs_attention', 'waiting_user', 'awaiting_host_tools', 'paused'])
def test_board_waiting_and_error_states_remain_bridge_owned(runtime, monkeypatch, status):
    row = a.register(runtime, 'one', 'Current topic')
    a.save(runtime, row, 'Human action remains pending', status=status, stage='audio_review', reason='current decision')
    a.write(a.project_dir(runtime, 'one')/'flow/state.json', dict(schema='keyword-to-film/v1',
            keywords=row['keywords'], status='running', pending=None, stage='render'))
    monkeypatch.setattr(a, 'hub', lambda *args, **kwargs: {'runs':[]})
    shown = dashboard.snapshot(runtime)['jobs'][0]
    assert shown['stage'] == 'audio_review' and shown['status'] == status
    assert shown['reason'] == 'current decision'
