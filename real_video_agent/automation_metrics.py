"""Opt-in stage measurements for bridged projects; no estimates of API billing."""
from contextlib import contextmanager
from datetime import datetime
import json

from . import automation_usage as usage


def record_worker_attempt(project, job_id, stage, attempt_path, *, usage_enabled=False):
    """Import a worker attempt only when usage collection was explicitly enabled."""
    config_path = project/'episode.json'
    config=json.loads(config_path.read_text(encoding='utf-8-sig')) if config_path.is_file() else {}
    if not (usage_enabled or config.get('automation_usage_enabled')):
        return {'enabled': False, 'imported': 0}
    result=usage.import_worker_attempt(project/'flow/usage.jsonl', project=project,
        attempt_path=attempt_path, project_id=project.name, job_id=job_id, stage=stage)
    return {'enabled': True, **result}


@contextmanager
def phase(project, stage):
    config=json.loads((project/'episode.json').read_text(encoding='utf-8'))
    if not config.get('automation_usage_enabled'):
        yield
        return
    ledger=project/'flow/usage.jsonl'
    events=usage.read_events(ledger)
    attempt=1+sum(e['stage']==stage and e['kind']=='pipeline_stage' for e in events)
    with usage.measure(ledger,project_id=project.name,job_id=None,stage=stage,
                       attempt=attempt,kind='pipeline_stage',count=1,
                       token_unknown_reason='Local pipeline stage; provider tokens are recorded separately when exposed',
                       currency_unknown_reason='No price or billing measurement returned by this stage'):
        yield


def snapshot(project):
    return usage.aggregate(project/'flow/usage.jsonl')


def record_public_tools(project, job_id, stage, *, usage_enabled=False):
    """Import completed broker receipts once; never assume missing usage is zero."""
    config_path=project/'episode.json'
    project_usage=json.loads(config_path.read_text(encoding='utf-8-sig')) if config_path.is_file() else {}
    if not (usage_enabled or project_usage.get('automation_usage_enabled')):
        return
    ledger=project/'flow/usage.jsonl'
    seen={e.get('metadata',{}).get('detail_code') for e in usage.read_events(ledger)
          if e.get('kind')=='public_tool'}
    for path in sorted((project/'flow/public-tool-results').glob('*.json')):
        if path.stem in seen:continue
        row=json.loads(path.read_text(encoding='utf-8-sig'))
        if not row.get('finished_at'):continue
        elapsed=(datetime.fromisoformat(row['finished_at'])-datetime.fromisoformat(row['started_at'])).total_seconds()
        files=[(project/name).resolve() for name in row.get('artifacts',{})]
        measured_bytes=(sum(f.stat().st_size for f in files)
                        if all(f.is_relative_to(project.resolve()) and f.is_file() for f in files) else None)
        usage.record_event(ledger,project_id=project.name,job_id=job_id,stage=stage+'/'+str(row.get('action','public_tool')),
                           attempt=1,kind='public_tool',provider='public_tool_broker',count=1,
                           started_at=row['started_at'],ended_at=row['finished_at'],elapsed_seconds=max(0,elapsed),
                           bytes=measured_bytes,token_unknown_reason='Not a language-model call',
                           currency_unknown_reason='No monetary billing measurement for local browser/public GET',
                           metadata={'detail_code':path.stem,'outcome':row['status']})
