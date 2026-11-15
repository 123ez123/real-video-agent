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
    children=[]
    flags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0
    try:
        children.append(subprocess.Popen(cli+['up'],env=env,cwd=a.REPO,creationflags=flags))
        children.append(subprocess.Popen([sys.executable,'-X','utf8','-m','real_video_agent.automation_dashboard',
                                         '--home',str(root)],cwd=a.REPO,creationflags=flags))
        print(f'Local dashboard: http://127.0.0.1:{cfg["dashboard_port"]}; scheduled production OFF',flush=True)
        while all(child.poll() is None for child in children):time.sleep(.5)
    except KeyboardInterrupt:
        pass
    finally:
        for child in children:
            if child.poll() is None:child.terminate()
        for child in children:
            try:child.wait(timeout=15)
            except subprocess.TimeoutExpired:child.kill();child.wait()
        # Hub workers can be detached: pause/finish production before stopping the supervisor.


if __name__=='__main__':main()
