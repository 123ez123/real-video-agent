"""Start the optional local hub and board; no scheduled job or OS service is installed.

Keep this supervisor running. Ctrl+C stops children. Run it from the project venv.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import time

from real_video_agent import automation as a
from real_video_agent import automation_recovery


def main():
    p=argparse.ArgumentParser();p.add_argument('--home');args=p.parse_args()
    root=a.home(args.home);cfg=a.config(root);hh=Path(cfg['hub_home'])
    env={**os.environ,'AGENT_AUTOLOOP_HOME':str(hh),'PYTHONUTF8':'1'}
    cli=['node','--disable-warning=ExperimentalWarning',str(hh/'app/bin/agent-autoloop.ts')]
    subprocess.run(cli+['check'],env=env,check=True)
    try:
        a.hub(root,'/v1/state',owner=True)
    except OSError:
        pass
    else:
        raise SystemExit('Hub already running; do not create a second Feishu listener.')
    flags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
    commands={
        'hub': cli+['up'],
        'dashboard': [sys.executable,'-X','utf8','-m','real_video_agent.automation_dashboard','--home',str(root)],
    }
    if cfg.get('public_tool_broker_enabled'):
        commands['public-tools']=[sys.executable,'-X','utf8','-m','real_video_agent.public_tool_broker','--home',str(root)]
    children={}; restarts={name:[] for name in commands}
    next_recovery=0
    def launch(name):
        children[name]=subprocess.Popen(commands[name],env=env,cwd=a.REPO,creationflags=flags)
    try:
        with a.locked(root/'supervisor.lock'):
            for name in commands:launch(name)
            print(f'Local dashboard: http://127.0.0.1:{cfg["dashboard_port"]}; scheduled production OFF',flush=True)
            while True:
                tick=time.monotonic()
                for name,child in list(children.items()):
                    if child.poll() is None:continue
                    recent=[t for t in restarts[name] if tick-t<600]
                    if len(recent)>=5:
                        raise RuntimeError(f'{name} repeatedly exited; inspect local supervisor log')
                    restarts[name]=recent+[tick]
                    print(f'{name} exited {child.returncode}; restarting existing service',flush=True)
                    launch(name)
                if tick>=next_recovery:
                    # Queue maintenance resumes authorized events; it discovers no
                    # topics and cannot pass a waiting human decision.
                    automation_recovery.tick(root)
                    a.write(root/'supervisor-health.json',{
                        'pid':os.getpid(),'at':a.now(),'scheduled_production':False,
                        'children':{name:{'pid':child.pid,'running':child.poll() is None,
                                          'recent_restarts':len(restarts[name])}
                                    for name,child in children.items()},
                    })
                    next_recovery=tick+10
                time.sleep(.5)
    except KeyboardInterrupt:
        pass
    finally:
        for child in children.values():
            if child.poll() is None:child.terminate()
        for child in children.values():
            try:child.wait(timeout=15)
            except subprocess.TimeoutExpired:child.kill();child.wait()
        # Hub workers can be detached: pause/finish production before stopping the supervisor.


if __name__=='__main__':main()
