"""Isolated real supervisor crash probes; no model, Feishu, schedules or approvals.

Copies only upstream application code into a NEW directory; creates fresh hub
keys and random ports. Never reads the real runtime configuration or controls
its services. All child processes belong to this invocation's process tree.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

from real_video_agent import automation as a
from real_video_agent.background_worker import _ProcessTree


def wait(check, description, seconds=90):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        try:
            value = check()
            if value: return value
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(.2)
    raise AssertionError('Timed out: ' + description)


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0)); return sock.getsockname()[1]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', required=True); parser.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    out = Path(args.out).resolve(); app = Path(args.app).resolve()
    if out.exists(): raise ValueError('Acceptance requires a fresh isolated directory')
    if not (app/'bin/agent-autoloop.ts').is_file(): raise ValueError('Upstream application missing')
    out.mkdir(parents=True); hh = out/'hub'; root = out/'runtime'
    hh.mkdir(); shutil.copytree(app, hh/'app', ignore=shutil.ignore_patterns('.git', 'node_modules', '.cache'))
    port = free_port(); board_port = free_port()
    while board_port == port: board_port = free_port()
    env = {**os.environ, 'AGENT_AUTOLOOP_HOME':str(hh), 'PYTHONUTF8':'1'}
    cli = ['node', '--disable-warning=ExperimentalWarning', str(hh/'app/bin/agent-autoloop.ts')]
    subprocess.run(cli+['init','--agent','codex','--no-service','--port',str(port)], env=env, check=True, capture_output=True)
    a.initialize(root, hh); a.configure_hub(root)
    cfg = a.config(root); cfg.update(dashboard_port=board_port, recovery_enabled=True)
    a.write(root/'config.json', cfg)
    hc = a.read(hh/'config.json'); hc['channels'] = {}; a.write(hh/'config.json', hc)
    rules = a.read(hh/'rules.json'); rules['channels'] = {}; rules.pop('defaultChannels', None)
    rules['rules'] = [rule for rule in rules['rules'] if rule['name'].startswith('EZ')]
    for rule in rules['rules']: rule.pop('channels', None)
    a.write(hh/'rules.json', rules)
    tree = _ProcessTree()
    report = {'started_at':a.now(), 'kind':'isolated_real_supervisor_faults_not_video_quality',
              'model_calls':0, 'human_approvals_submitted':0, 'production_runtime_touched':False, 'tests':[]}
    def health(): return a.read(root/'supervisor-health.json')
    def row(identifier): return a.read(root/'jobs'/f'{identifier}.json')
    def settled(): return not any(run['state'] in ('claimed','queued') for run in a.hub(root,'/v1/state',owner=True)['runs'])
    def board():
        with urllib.request.urlopen(f'http://127.0.0.1:{board_port}', timeout=3) as response:
            return response.status == 200
    def crash_child(name):
        # PIDs come only from this isolated supervisor's current health document.
        state = health(); assert state['pid'] == supervisor_pid
        pid = state['children'][name]['pid']
        assert pid not in (os.getpid(), process.pid, supervisor_pid)
        if os.name == 'nt':
            subprocess.run(['taskkill','/PID',str(pid),'/F'], check=True, capture_output=True)
        else:
            import signal
            os.kill(pid, signal.SIGKILL)
        return pid
    with (out/'supervisor.log').open('w', encoding='utf-8') as log:
        process = subprocess.Popen([sys.executable,'-X','utf8',str(a.REPO/'scripts/start_automation.py'),'--home',str(root)],
            env=env, cwd=a.REPO, stdout=log, stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
            start_new_session=os.name != 'nt')
        tree.attach(process)
        try:
            wait(lambda:a.hub(root,'/v1/state',owner=True), 'isolated hub')
            wait(board, 'isolated board'); before = wait(health, 'supervisor health')
            # Windows venv python.exe may be a launcher, with a different real
            # interpreter PID. This fresh-directory health belongs to our tree.
            supervisor_pid = before['pid']
            hub_pid = before['children']['hub']['pid']; old_board = crash_child('dashboard')
            after = wait(lambda:health() if health()['children']['dashboard']['pid'] != old_board else None, 'dashboard restart')
            wait(board, 'restarted board')
            assert after['children']['hub']['pid'] == hub_pid
            report['tests'].append({'case':'dashboard_crash_independent_restart','passed':True,'hub_pid_unchanged':True})

            a.register(root,'human-wait','Technical missing source, never approve',mode='probe',require_source=True)
            a.emit(root,'human-wait')
            wait(lambda:row('human-wait')['status'] == 'waiting_user', 'human wait')
            wait(settled, 'wait receipt committed')
            decision = row('human-wait')['decision']
            cards_before = a.hub(root,'/v1/state',owner=True)['cards']
            assert cards_before

            # Durable continuation intent fixture. It is NOT a claimed model
            # result or editorial approval; only a short FFmpeg technical probe.
            a.register(root,'outbox','Registered technical outbox fault',mode='probe')
            item = row('outbox'); item['host_dispatch'] = {'status':'pending','event_id':'outbox:stable-resume'}
            a.write(root/'jobs/outbox.json',item)
            board_pid = health()['children']['dashboard']['pid']; old_hub = crash_child('hub')
            after = wait(lambda:health() if health()['children']['hub']['pid'] != old_hub else None, 'hub restart')
            assert after['children']['dashboard']['pid'] == board_pid
            wait(lambda:row('outbox')['status'] == 'probe_complete', 'original outbox resumed', seconds=120)
            wait(settled, 'outbox settled')
            checkpoint = a.read(a.project_dir(root,'outbox')/'probe-checkpoint.json')
            assert checkpoint['decoded'] and checkpoint['bytes'] > 0
            report['tests'].append({'case':'hub_crash_original_registered_outbox_resumes','passed':True,
                                    'board_pid_unchanged':True,'decoded':True})

            media = a.project_dir(root,'outbox')/'technical-probe.mp4'
            snapshot = a.sha(media), media.stat().st_mtime_ns
            cached = a.emit(root,'outbox','outbox:stable-resume')
            event_file = root/'event-outbox/outbox'/f'{a.fingerprint("outbox:stable-resume")}.json'
            durable = a.read(event_file)
            assert cached == durable['response']
            # The local outbox returns its original receipt without a second
            # POST. Separately exercise upstream event-ID deduplication.
            duplicate = a.hub(root,'/v1/events',durable['event'])
            assert duplicate['duplicate'] is True
            wait(settled, 'duplicate settled')
            assert snapshot == (a.sha(media), media.stat().st_mtime_ns)
            report['tests'].append({'case':'stable_event_deduplicated','passed':True,'sha256':snapshot[0],'mtime_unchanged':True})

            state = a.hub(root,'/v1/state',owner=True)
            assert row('human-wait')['status'] == 'waiting_user' and row('human-wait')['decision'] == decision
            assert not (a.project_dir(root,'human-wait')/'technical-probe.mp4').exists()
            assert a.config(root)['scheduled_production'] is False and health()['scheduled_production'] is False
            # Rules have only event triggers, never schedules or discovery timers.
            assert all(rule['when'] == {'source':'local','types':[kind]}
                       for rule,kind in zip(rules['rules'],['video.manual','video.probe']))
            report['tests'].append({'case':'human_wait_preserved_no_timers','passed':True,'human_approvals_submitted':0})
            report.update(passed=True, finished_at=a.now(), runs=[{'state':run['state'],'attempts':run['attempts']} for run in state['runs']])
        except Exception as exc:
            report.update(passed=False, error=f'{type(exc).__name__}: {str(exc)}', finished_at=a.now())
            raise
        finally:
            a.write(out/'report.json', report)
            tree.close()
            process.wait(timeout=20)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__': main()
