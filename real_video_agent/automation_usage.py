"""Append-only usage ledger for automation stages.

Callers may record data returned by a real CLI or measured locally. Missing
measurements stay null; estimates and prompts are deliberately not accepted.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import time


_NUMERIC = ('elapsed_seconds', 'input_tokens', 'input_cached_tokens', 'output_tokens',
            'count', 'bytes', 'currency_amount')
_TEXT = ('project_id', 'job_id', 'stage', 'kind', 'provider', 'model',
         'token_unknown_reason', 'bytes_unknown_reason', 'currency_unknown_reason')
_METADATA_KEYS = {'outcome', 'reason', 'operation', 'source', 'detail_code'}


def _now():
    return datetime.now(timezone.utc).isoformat()


def record_event(ledger_path, *, project_id, job_id, stage, attempt, kind,
                 provider=None, model=None, started_at=None, ended_at=None,
                 elapsed_seconds=None, input_tokens=None, input_cached_tokens=None,
                 output_tokens=None, token_unknown_reason=None, count=None, bytes=None,
                 bytes_unknown_reason=None, currency_amount=None,
                 currency_unknown_reason=None, observable=True, metadata=None):
    """Append one JSONL event; unknown measurements must remain null."""
    if not isinstance(attempt, int) or attempt < 1:
        raise ValueError('attempt must be a positive integer')
    values = locals().copy()
    row = {key: values[key] for key in _TEXT}
    metadata = metadata or {}
    if not isinstance(metadata, dict) or set(metadata)-_METADATA_KEYS:
        raise ValueError('metadata contains unsupported fields')
    if any(not isinstance(v, (str, int, float, bool, type(None))) for v in metadata.values()):
        raise ValueError('metadata values must be scalar')
    row.update(attempt=attempt, started_at=started_at, ended_at=ended_at,
               observable=bool(observable), metadata=metadata)
    for key in _NUMERIC:
        value = values[key]
        if value is not None and (not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value < 0):
            raise ValueError(f'{key} must be a nonnegative number or null')
        row[key] = value
    if not observable:
        for key in _NUMERIC:
            if row[key] is not None:
                raise ValueError('unobservable events cannot claim measured usage')
    path = Path(ledger_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n')
    return row


@contextmanager
def measure(ledger_path, *, project_id, job_id, stage, attempt, kind,
            provider=None, model=None, **usage):
    """Record elapsed wall time and success/failure without swallowing errors."""
    started_at = _now()
    start = time.monotonic()
    outcome = 'success'
    try:
        yield
    except BaseException:
        outcome = 'error'
        raise
    finally:
        record_event(ledger_path, project_id=project_id, job_id=job_id,
                     stage=stage, attempt=attempt, kind=kind, provider=provider,
                     model=model, started_at=started_at, ended_at=_now(),
                     elapsed_seconds=max(0.0, time.monotonic()-start),
                     metadata={'outcome': outcome}, **usage)


def record_unobservable(ledger_path, *, project_id, job_id, stage, attempt,
                        kind='agent_usage', reason='usage not exposed by host/subagent'):
    """Explicitly mark host/subagent usage as not observable, never as zero."""
    return record_event(ledger_path, project_id=project_id, job_id=job_id,
                        stage=stage, attempt=attempt, kind=kind, observable=False,
                        token_unknown_reason=reason, bytes_unknown_reason=reason,
                        currency_unknown_reason=reason, metadata={'reason': reason})


def read_events(ledger_path):
    path = Path(ledger_path)
    if not path.exists():
        return []
    with path.open(encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


def parse_codex_usage(stdout):
    """Extract normalized usage from Codex JSONL turn.completed events only."""
    found = []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except (ValueError, TypeError):
            continue
        if event.get('type') != 'turn.completed':
            continue
        payload = event.get('usage') or (event.get('payload') or {}).get('usage')
        if not isinstance(payload, dict):
            payload = {}
        found.append({
            'input_tokens': payload.get('input_tokens'),
            'input_cached_tokens': payload.get('cached_input_tokens', payload.get('input_cached_tokens')),
            'output_tokens': payload.get('output_tokens'),
            'token_unknown_reason': None if all(payload.get(k) is not None for k in
                ('input_tokens', 'output_tokens')) else 'turn.completed usage omitted token field',
        })
    return found


def import_worker_attempt(ledger_path, *, project, attempt_path, project_id, job_id, stage):
    """Import one persisted worker attempt once, including only observed completed turns.

    The caller serializes imports with the project bridge lock. A worker killed
    before writing its final attempt record can still leave completed turns in
    events.jsonl; those are recorded and a separate null-valued event marks the
    interrupted, possibly billable in-flight turn.
    """
    root = Path(project).resolve()
    path = Path(attempt_path).resolve()
    if not path.is_relative_to(root) or path.name != 'attempt.json':
        raise ValueError('Worker attempt must be a project-local attempt.json')
    try:
        number = int(path.parent.name)
    except ValueError as exc:
        raise ValueError('Worker attempt directory must have its numeric attempt ID') from exc
    if number < 1 or path.parent.parent.name != str(job_id):
        raise ValueError('Worker attempt does not match the pending job')
    attempt = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(attempt, dict):
        raise ValueError('Worker attempt record must be an object')
    stdout_value = attempt.get('stdout_path')
    if not isinstance(stdout_value, str):
        raise ValueError('Worker attempt has no stdout event path')
    stdout = Path(stdout_value)
    if not stdout.is_absolute():
        stdout = root / stdout
    stdout = stdout.resolve()
    if not stdout.is_relative_to(root):
        raise ValueError('Worker event log escapes the project')
    stream = stdout.read_text(encoding='utf-8', errors='replace') if stdout.is_file() else ''
    turns = parse_codex_usage(stream)
    ledger = Path(ledger_path)
    relative_id = path.relative_to(root).as_posix()
    prior_events = read_events(ledger)
    existing = {event.get('metadata', {}).get('detail_code') for event in prior_events
                if event.get('kind') == 'model_call'}
    legacy_turns = 0
    if attempt.get('finished_at'):
        legacy_turns = sum(event.get('kind') == 'model_call'
            and event.get('job_id') == job_id and event.get('stage') == stage
            and event.get('started_at') == attempt.get('started_at')
            and event.get('ended_at') == attempt.get('finished_at')
            and not event.get('metadata', {}).get('detail_code') for event in prior_events)
    legacy_unknown = not turns and legacy_turns > 0
    event_ids = ([] if legacy_unknown else
                 [f'worker:{relative_id}:turn:{index}' for index in range(len(turns))])
    incomplete = not attempt.get('finished_at') or attempt.get('status') in ('starting', 'started')
    if incomplete:
        event_ids.append(f'worker:{relative_id}:incomplete')
    elif not turns and not legacy_unknown:
        event_ids.append(f'worker:{relative_id}:unknown')
    missing = [event_id for event_id in event_ids if event_id not in existing]
    imported = 0
    for index, (event_id, turn) in enumerate(zip(event_ids, turns)):
        if index < legacy_turns or event_id not in missing:
            continue
        record_event(ledger, project_id=project_id, job_id=job_id, stage=stage,
                     attempt=number, kind='model_call', provider='codex_cli',
                     model=attempt.get('model'), started_at=attempt.get('started_at'),
                     ended_at=attempt.get('finished_at'),
                     elapsed_seconds=attempt.get('elapsed_seconds') if index == 0 else None,
                     count=1 if index == 0 and legacy_turns == 0 else 0,
                     input_tokens=turn.get('input_tokens'),
                     input_cached_tokens=turn.get('input_cached_tokens'),
                     output_tokens=turn.get('output_tokens'),
                     token_unknown_reason=turn.get('token_unknown_reason'),
                     currency_unknown_reason='Subscription quota/currency billing is not exposed by this CLI',
                     metadata={'outcome': attempt.get('status'), 'detail_code': event_id})
        imported += 1
    unknown_id = (f'worker:{relative_id}:incomplete' if incomplete else
                  f'worker:{relative_id}:unknown' if not turns and not legacy_unknown else None)
    if unknown_id and unknown_id in missing:
        record_event(ledger, project_id=project_id, job_id=job_id, stage=stage,
                     attempt=number, kind='model_call', provider='codex_cli',
                     model=attempt.get('model'), started_at=attempt.get('started_at'),
                     ended_at=attempt.get('finished_at'),
                     elapsed_seconds=attempt.get('elapsed_seconds') if not turns else None,
                     count=1 if not turns else 0,
                     input_tokens=None, input_cached_tokens=None, output_tokens=None,
                     token_unknown_reason=('worker process interrupted; an in-flight turn may have usage'
                                           if incomplete else 'no completed turn usage was emitted'),
                     currency_unknown_reason='Subscription quota/currency billing is not exposed by this CLI',
                     metadata={'outcome': attempt.get('status'), 'detail_code': unknown_id})
        imported += 1
    return {'attempt_id': relative_id, 'imported': imported, 'turns': len(turns),
            'usage_unknown': bool(unknown_id or legacy_unknown)}


def _sum_known(rows, key):
    vals = [row.get(key) for row in rows]
    known = sum(v for v in vals if v is not None)
    unknown = sum(v is None for v in vals)
    reason_key = ('token_unknown_reason' if key.endswith('_tokens') else
                  'currency_unknown_reason' if key=='currency_amount' else key+'_unknown_reason')
    reasons = sorted({row.get(reason_key) for row in rows
                      if row.get(key) is None and row.get(reason_key)})
    return known, unknown, reasons


def aggregate(ledger_path):
    """Aggregate measured values by stage and overall; null propagates unknown."""
    events = read_events(ledger_path)
    groups = {'total': events}
    for stage in sorted({row['stage'] for row in events}):
        groups[stage] = [row for row in events if row['stage'] == stage]
    result = {}
    for name, rows in groups.items():
        values = {}
        for key in _NUMERIC:
            known, unknown, reasons = _sum_known(rows, key)
            values[key+'_known_total'] = known
            values[key+'_unknown_count'] = unknown
            values[key+'_unknown_reasons'] = reasons
        values.update(events=len(rows), attempts=len({(r['job_id'], r['stage'], r['attempt']) for r in rows}),
                      unobservable_events=sum(not r['observable'] for r in rows))
        result[name] = values
    return result
