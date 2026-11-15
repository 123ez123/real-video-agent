"""Real contained subprocesses, synthetic CLI responses; no model/API calls."""
import json
import sys
from pathlib import Path

import pytest

from real_video_agent import automation as a, background_worker as worker


@pytest.fixture
def setup(tmp_path):
    project = tmp_path/'episode'; project.mkdir()
    repo = tmp_path/'repo'; repo.mkdir(); (repo/'AGENTS.md').write_text('Synthetic instructions only')
    job = {'id':'001', 'kind':'research', 'payload':{'query':'Public fixture'}}
    a.write(project/'flow/state.json', {'pending':job, 'status':'awaiting_agent_tools'})
    config = {'codex_program':sys.executable, 'model':'fixture-model', 'effort':'low', 'model_timeout_seconds':10}
    return project, repo, job, config


def install_fake(project, body):
    # Python interprets the `exec` file while subsequent CLI options go to sys.argv.
    (project/'exec').write_text('import json, pathlib, sys, time, subprocess\n'
        'prompt=sys.stdin.read()\n'
        'final=pathlib.Path(sys.argv[sys.argv.index("-o")+1])\n'+body, encoding='utf-8')


SUCCESS = '''
artifact=pathlib.Path('notes.txt');artifact.write_text('Real fixture output')
result=final.parent/'result.json'
result.write_text(json.dumps({'job_id':'001','worker':'active_agent','status':'done',
    'summary':'Synthetic worker result','artifacts':['notes.txt']}))
final.write_text(json.dumps({'outcome':'ready','result_path':result.relative_to(pathlib.Path.cwd()).as_posix(),
    'category':'','summary':'Fixture only'}))
print(json.dumps({'type':'item.completed','item':{'type':'command_execution','status':'completed','exit_code':0}}))
print(json.dumps({'type':'turn.completed','usage':{'input_tokens':10,'cached_input_tokens':3,'output_tokens':2}}))
'''


def test_executor_binds_result_usage_and_resume_without_relaunch(setup):
    project, repo, job, config = setup; install_fake(project, SUCCESS)
    config['model_by_job'] = {'research':'fixture-small'}
    result = worker.execute_job(project, job, config=config, repo=repo)
    assert result['status'] == 'result_ready' and result['model'] == 'fixture-small'
    assert result['process_tree_cleaned'] is True and result['pending_sha256'] == a.fingerprint(job)
    assert result['usage'][0]['input_tokens'] == 10
    assert result['tool_events'][0]['kind'] == 'command_execution'
    assert a.read(project/'flow/state.json')['pending'] == job
    reuse = worker.execute_job(project, job, config=config, repo=repo)
    assert reuse['status'] == 'result_ready' and reuse['attempt_path'] == result['attempt_path']
    assert len(list((project/'flow/worker-attempts/001').glob('*/attempt.json'))) == 1
    (project/'notes.txt').write_text('Changed since the worker reviewed it')
    assert worker.resume_check(project, job)['status'] == 'result_changed'


def test_transient_failure_before_work_can_have_one_explicit_new_attempt(setup):
    project, repo, job, config = setup
    install_fake(project, 'print("connection reset", file=sys.stderr)\nsys.exit(2)\n')
    first = worker.execute_job(project, job, config=config, repo=repo)
    assert first['classification'] == 'network_transient' and first['retry_safe'] is True
    install_fake(project, SUCCESS)
    second = worker.execute_job(project, job, config=config, repo=repo)
    assert second['status'] == 'result_ready' and second['attempt_path'] != first['attempt_path']


def test_timeout_kills_the_entire_child_tree_and_does_not_claim_safe_retry(setup):
    project, repo, job, config = setup
    install_fake(project, "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'])\n"
        "pathlib.Path('child.pid').write_text(str(child.pid))\ntime.sleep(60)\n")
    result = worker.execute_job(project, job, config=config, repo=repo, timeout_seconds=1)
    assert result['timed_out'] and result['process_tree_cleaned']
    assert result['classification'] == 'timeout' and result['retry_safe'] is False
    child_pid = int((project/'child.pid').read_text())
    assert worker._process_identity(child_pid)['alive'] is False
    assert worker.execute_job(project, job, config=config, repo=repo)['status'] == 'blocked'


def test_worker_cannot_modify_controller_or_approve_audio(setup):
    project, repo, job, config = setup
    install_fake(project, SUCCESS+"pathlib.Path('flow/state.json').write_text('{}')\n")
    result = worker.execute_job(project, job, config=config, repo=repo)
    assert result['classification'] == 'controller_state_changed' and not result['retry_safe']
    audio = {**job, 'kind':'audio_review'}; a.write(project/'flow/state.json', {'pending':audio})
    with pytest.raises(ValueError, match='listening'): worker.execute_job(project, audio, config=config, repo=repo)


def test_model_claims_and_final_message_cannot_substitute_for_tool_evidence(setup):
    project, repo, job, config = setup
    install_fake(project, "final.write_text(json.dumps({'outcome':'ready','result_path':'made-up.json','category':'','summary':'done'}))\n")
    result = worker.execute_job(project, job, config=config, repo=repo)
    assert result['classification'] == 'invalid_or_unreadable_result' and not result['retry_safe']
    assert worker.observed_tools(json.dumps({'type':'item.completed','item':{'type':'agent_message','text':'I used imagegen'}})) == []


@pytest.mark.parametrize('error,kind', [('invalid API key','authentication'), ('usage limit reached','quota'),
                                     ('model is not supported','unsupported_model'), ('rate limit 429','rate_limit')])
def test_error_classification_does_not_retry_auth_quota_or_possible_work(error, kind):
    result = worker.classify_failure('', error)
    assert result['classification'] == kind
    assert result['retry_safe'] is (kind == 'rate_limit')
    started = json.dumps({'type':'item.started','item':{'type':'command_execution'}})
    assert worker.classify_failure(started, error)['retry_safe'] is False


def test_executor_keeps_user_config_and_does_not_inject_unverified_mcp_tables(setup):
    project, repo, job, config = setup
    config['disabled_mcp_servers'] = ['cua_repl', 'node_repl', 'shuo_canvas']
    install_fake(project, "pathlib.Path('argv.json').write_text(json.dumps(sys.argv))\n"+SUCCESS)
    result = worker.execute_job(project, job, config=config, repo=repo)
    assert result['status'] == 'result_ready'
    args = a.read(project/'argv.json')
    assert not any('mcp_servers.' in arg for arg in args)
    assert '--ignore-user-config' not in args
    assert args[args.index('--sandbox')+1] == 'workspace-write'
    assert 'approval_policy="never"' in args and 'web_search="live"' in args


def test_early_configuration_exit_preserves_exit_code_despite_real_broken_pipe(setup, monkeypatch):
    project, repo, job, config = setup
    (project/'exec').write_text('import sys, time\ntime.sleep(.1)\n'
        'sys.stderr.write("Error loading config.toml: invalid transport in mcp_servers.cua_repl\\n")\n'
        'sys.stderr.flush()\nsys.exit(78)\n', encoding='utf-8')
    original = worker.subprocess.Popen
    class PromptPipe:
        def __init__(self, pipe): self.pipe = pipe
        def write(self, value): return self.pipe.write(value*100)
        def close(self): return self.pipe.close()
    def launch(*args, **kwargs):
        process = original(*args, **kwargs)
        process.stdin = PromptPipe(process.stdin)
        return process
    monkeypatch.setattr(worker.subprocess, 'Popen', launch)
    result = worker.execute_job(project, job, config=config, repo=repo)
    assert result['status'] == 'failed' and result['classification'] == 'configuration'
    assert result['exit_code'] == 78 and result['retry_safe'] is False
    assert result['process_tree_cleaned'] is True and 'BrokenPipe' in result['process_error']
    assert result['tool_events'] == [] and result['usage'] == []
    assert a.read(Path(result['attempt_path']))['exit_code'] == 78


@pytest.mark.parametrize('observed', [{'pid':123,'alive':True,'creation':'original'},
                                    {'pid':123,'alive':None,'creation':None}])
def test_interrupt_ack_rejects_live_or_unknown_original_identity(observed, monkeypatch):
    monkeypatch.setattr(worker, '_process_identity', lambda pid: observed)
    with pytest.raises(ValueError, match='alive or its identity is unknown'):
        worker._confirmed_dead({'pid':123,'creation':'original'})


def test_interrupt_ack_pid_reuse_is_old_process_death_not_new_process_authority(monkeypatch):
    reused = {'pid':123,'alive':True,'creation':'new-process'}
    monkeypatch.setattr(worker, '_process_identity', lambda pid: reused)
    assert worker._confirmed_dead({'pid':123,'creation':'old-process'}) == reused
    with pytest.raises(ValueError, match='missing'):
        worker._confirmed_dead({'pid':123})


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows JobObject parent-death regression')
def test_parent_crash_kills_job_tree_and_explicit_ack_permits_only_one_bound_retry(setup):
    import os, subprocess, time
    project, repo, job, config = setup
    install_fake(project, "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'])\n"
        "pathlib.Path('child.pid').write_text(str(child.pid))\n"
        "pathlib.Path('partial.txt').write_text('Preserved partial output')\n"
        "print(json.dumps({'type':'turn.completed','usage':{'input_tokens':12,'output_tokens':3}}),flush=True)\n"
        "time.sleep(60)\n")
    packet = project/'driver-input.json'; a.write(packet,dict(project=str(project),repo=str(repo),job=job,config=config))
    script = ('import json,sys;from real_video_agent.background_worker import execute_job;'
              'd=json.load(open(sys.argv[1],encoding="utf-8"));execute_job(d["project"],d["job"],config=d["config"],repo=d["repo"])')
    code_root = Path(worker.__file__).resolve().parents[1]
    err_path = project/'driver-stderr.log'
    err_stream = err_path.open('w', encoding='utf-8')
    proc = subprocess.Popen([sys.executable,'-c',script,str(packet)], cwd=code_root,
                            env={**os.environ,'PYTHONPATH':str(code_root)}, stderr=err_stream,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    attempt_path = project/'flow/worker-attempts/001/0001/attempt.json'
    deadline = time.monotonic()+15
    try:
        while not (project/'child.pid').exists():
            assert proc.poll() is None, 'Synthetic executor exited: '+err_path.read_text(encoding='utf-8')
            if time.monotonic()>deadline: raise AssertionError('Synthetic job did not start')
            time.sleep(.05)
        attempt = a.read(attempt_path); child = int((project/'child.pid').read_text())
        assert worker.resume_check(project,job)['status'] == 'running'
        # Kill only the exact recorded synthetic executor (Windows venv launchers
        # can have a different PID), bypassing its finally block.
        executor_pid = attempt['executor_identity']['pid']
        subprocess.run(['taskkill','/PID',str(executor_pid),'/F'],check=True,capture_output=True)
        proc.wait(timeout=10)
        deadline = time.monotonic()+10
        while worker._process_identity(child)['alive'] is not False and time.monotonic()<deadline:
            time.sleep(.05)
        assert worker._process_identity(child)['alive'] is False
        assert worker.resume_check(project,job)['status'] == 'interrupted_unknown'
        assert worker.execute_job(project,job,config=config,repo=repo)['status'] == 'blocked'
        review = worker.acknowledge_interrupted(project,
            'Inspected partial text and logs; no external writes; authorize one new fixture attempt.', ['partial.txt'])
        assert review['budget_reset'] is False and review['attempt_sha256'] == a.sha(attempt_path)
        updated = a.read(attempt_path)
        assert updated['usage'][0]['input_tokens'] == 12
        assert updated['interruption_review']['original_record']
        assert worker.resume_check(project,job)['status'] == 'reviewed_retry_allowed'
        (project/'partial.txt').write_text('Changed after inspection')
        assert worker.resume_check(project,job)['status'] == 'interrupted_artifacts_changed'
        (project/'partial.txt').write_text('Preserved partial output')
        install_fake(project, SUCCESS)
        second = worker.execute_job(project,job,config=config,repo=repo)
        assert second['status'] == 'result_ready' and second['attempt_path'] != str(attempt_path)
        assert len(list((project/'flow/worker-attempts/001').glob('*/attempt.json'))) == 2
        assert worker.execute_job(project,job,config=config,repo=repo)['attempt_path'] == second['attempt_path']
    finally:
        if proc.poll() is None:
            subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'],capture_output=True)
            proc.wait(timeout=10)
        err_stream.close()
