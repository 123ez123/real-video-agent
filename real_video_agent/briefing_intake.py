"""Manual briefing intake with durable idempotency. No timer or publication.

Fetches discovery evidence only. Host original-source verification, selection,
writing, dual reviews and production remain required; fetched text is not fact.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from . import aihot_source, briefing_runs

def prepare(root,edition,*,at=None,collector=aihot_source.collect):
    root=Path(root).resolve();root.mkdir(parents=True,exist_ok=True)
    registration=briefing_runs.ensure_run(root/'state',edition,at)
    row=registration['run'];identity=row['id']
    recoverable=(row['status']=='ready' and row['attempts']
                 and row['attempts'][-1]['stage']=='research'
                 and row['attempts'][-1]['status']=='reconciled_no_effect'
                 and not any(a['stage']=='research' and a['status']=='succeeded' for a in row['attempts']))
    if not registration['created'] and row['attempts'] and not recoverable:
        return {'status':'existing_run_no_reexecution','run_id':identity,'run_status':row['status'],
                'scheduled':False,'published':False}
    attempt=briefing_runs.begin_attempt(root/'state',identity,'research')
    folder=root/identity/'discovery'/attempt['id'];folder.mkdir(parents=True,exist_ok=True)
    reports=[]
    try:
        for endpoint in ('latest','hot'):
            reports.append(collector(folder,endpoint))
        manifest={'schema':'briefing-intake/v1','run_id':identity,'created_at':datetime.now(timezone.utc).isoformat(),
                  'reports':reports,'original_sources_verified':False,'selection_pending':True,
                  'scheduled':False,'published':False}
        file=folder/'manifest.json';file.write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
        if not any(r.get('status')=='retrieved' for r in reports):
            briefing_runs.fail_attempt(root/'state',identity,attempt['id'],'network',effects_known_absent=True)
            return {'status':'source_unavailable_host_fallback_required','run_id':identity,'notification_required':True,'manifest':str(file)}
        briefing_runs.finish_attempt(root/'state',identity,attempt['id'],receipt_sha256=hashlib.sha256(file.read_bytes()).hexdigest())
        return {'status':'awaiting_host_original_source_verification_and_selection','run_id':identity,'manifest':str(file),
                'scheduled':False,'published':False,'automatic_production_ready':False}
    except Exception:
        briefing_runs.fail_attempt(root/'state',identity,attempt['id'],'validation',effects_known_absent=True)
        raise

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('root');p.add_argument('--edition',required=True,choices=['morning','evening'])
    a=p.parse_args();print(json.dumps(prepare(a.root,a.edition),ensure_ascii=False,indent=2))
if __name__=='__main__':main()
