"""Three unattended real-hub probes. No LLM, Feishu send or production approval.

Run with the project's Python. Report is evidence for orchestration, NOT films.
Owner answers below are explicitly simulated in a fresh isolated test hub.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

from real_video_agent import automation as a


def wait(check, description, seconds=60):
    end = time.monotonic()+seconds
    while time.monotonic()<end:
        try:
            result=check()
            if result: return result
        except (OSError, ValueError): pass
        time.sleep(.25)
    raise AssertionError('Timed out: '+description)


def main():
    p=argparse.ArgumentParser();p.add_argument('--app',required=True);p.add_argument('--out',required=True)
    args=p.parse_args(); out=Path(args.out).resolve()
    if out.exists(): raise ValueError('Use a fresh acceptance directory')
    out.mkdir(parents=True); hh=out/'hub'; rt=out/'runtime'
    with socket.socket() as s: s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    env={**os.environ,'AGENT_AUTOLOOP_HOME':str(hh),'PYTHONUTF8':'1'}
    cli=['node','--disable-warning=ExperimentalWarning',str(Path(args.app).resolve()/'bin/agent-autoloop.ts')]
    subprocess.run(cli+['init','--agent','codex','--no-service','--port',str(port)],env=env,check=True,capture_output=True)
    a.initialize(rt,hh);a.configure_hub(rt)
    rules=a.read(hh/'rules.json');rules['channels']={};rules['rules']=[r for r in rules['rules'] if r['name'].startswith('EZ')]
    for r in rules['rules']:r.pop('channels',None)
    a.write(hh/'rules.json',rules)
    cfg=a.read(hh/'config.json');cfg['channels']={};a.write(hh/'config.json',cfg)
    subprocess.run(cli+['check'],env=env,check=True,capture_output=True)
    log=(out/'hub.log').open('w',encoding='utf-8')
    def start():
        proc=subprocess.Popen(cli+['up'],env=env,stdout=log,stderr=log,
                              creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        wait(lambda:a.hub(rt,'/v1/state',owner=True),'hub ready');return proc
    def row(id):return a.read(rt/'jobs'/f'{id}.json')
    def finished(id):return row(id)['status']=='probe_complete'
    def settled():return not any(r['state'] in ('claimed','queued') for r in a.hub(rt,'/v1/state',owner=True)['runs'])
    report={'started_at':a.now(),'kind':'real_hub_technical_probes_not_editorial_videos',
            'model_calls':0,'feishu_callbacks':'not tested here; separate real account acceptance required','tests':[]}
    proc=start()
    try:
        # 1: actual detached command worker encodes/decodes a short clip.
        a.register(rt,'normal','正常短流程',mode='probe');event=a.emit(rt,'normal')
        wait(lambda:finished('normal'),'normal complete');wait(settled,'normal settled')
        cp=a.read(a.project_dir(rt,'normal')/'probe-checkpoint.json')
        assert cp['decoded'] and cp['bytes']>0
        report['tests'].append({'case':'normal_encode_decode','passed':True,'event':event['event'],**cp})
        # 2: persisted duplicate IDs + fresh equivalent event after hub restart.
        a.register(rt,'restart','重启与重复投递',mode='probe');a.emit(rt,'restart')
        wait(lambda:finished('restart'),'restart initial complete');wait(settled,'restart settled')
        media=a.project_dir(rt,'restart')/'technical-probe.mp4';before=(a.sha(media),media.stat().st_mtime_ns)
        duplicate=a.emit(rt,'restart');assert duplicate['duplicate'] is True
        proc.terminate();proc.wait(timeout=15);proc=start()
        a.emit(rt,'restart','restart:duplicate-new-id');wait(settled,'duplicate settled')
        assert (a.sha(media),media.stat().st_mtime_ns)==before
        report['tests'].append({'case':'duplicate_and_hub_restart','passed':True,'sha256':before[0],'mtime_unchanged':True})
        # 3: recover missing input; owner API is SIMULATED only in this isolated hub.
        a.register(rt,'recover','缺输入等待与恢复',mode='probe',require_source=True)
        a.emit(rt,'recover');wait(lambda:row('recover')['status']=='waiting_user','missing input waits')
        wait(settled,'waiting receipt committed')
        cards=a.hub(rt,'/v1/state',owner=True)['cards'];card=next(c for c in cards if c.get('about','').startswith('recover:'))
        assert not (a.project_dir(rt,'recover')/'technical-probe.mp4').exists()
        (a.project_dir(rt,'recover')/'source-ready.txt').write_text('technical test input restored')
        answer=a.hub(rt,f'/v1/cards/{card["id"]}/answer',{'choice':0},owner=True)
        wait(lambda:finished('recover'),'recovery complete');wait(settled,'recovery settled')
        again=a.hub(rt,f'/v1/cards/{card["id"]}/answer',{'choice':0},owner=True)
        assert again['changed'] is False
        report['tests'].append({'case':'missing_input_wait_recover','passed':True,'simulated_owner':True,'duplicate_answer_ignored':True})
        report['passed']=all(x['passed'] for x in report['tests']);report['finished_at']=a.now()
        report['runs']=[{'id':r['id'],'state':r['state'],'attempts':r['attempts']} for r in a.hub(rt,'/v1/state',owner=True)['runs']]
        a.write(out/'report.json',report);print(json.dumps(report,ensure_ascii=False,indent=2))
    finally:
        proc.terminate();proc.wait(timeout=15);log.close()


if __name__=='__main__':main()
