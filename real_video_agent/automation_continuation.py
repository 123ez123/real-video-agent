"""Resume evidence-blocked host jobs without accepting their blocked result.

The module only creates a fresh pending research/supplement request. It never
submits a result, edits evidence or narration, increases project-call budgets,
or treats a worker's blocked report as controller success.
"""
from __future__ import annotations

import json
import copy
from pathlib import Path
import re

from . import autopilot
from . import automation as a
from .background_worker import _current_job
from .download_support import digest, write_json


ELIGIBLE = {'evidence_insufficient', 'material_shortage'}
KINDS = {'research', 'draft', 'inspect', 'supplement'}
ID = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}$')


def _inside(root, value, label):
    path = Path(value)
    if not path.is_absolute():
        path = root / path
    path = path.resolve()
    if not path.is_relative_to(root):
        raise ValueError(f'{label} must remain inside the project')
    return path


def _audio_snapshot(root):
    review = root / 'research/audio-review.json'
    if not review.is_file():
        return None
    try:
        from .editorial_gates import require_audio_approval
        packet = require_audio_approval(root)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return {'packet_sha256': packet['sha256'], 'inputs': packet['inputs'],
            'review_sha256': digest(review)}


def _source_snapshot(root):
    names = ('research/evidence.json', 'research/topic-candidates.json', 'brief.json', 'script.json',
             'shot-bank.json', 'voice/timing.json', 'voice/narration.wav', 'research/audio-review.json')
    return {name: digest(root / name) for name in names if (root / name).is_file()}


def _verify_source_snapshot(root, plan):
    if _source_snapshot(root) != plan['inputs'].get('source_files', {}):
        raise ValueError('Research, authored text, or approved media changed after continuation proposal')


def _make_payload(root, state, job, report, report_path, next_kind, plan_id, audio):
    summary = report['summary'].strip()
    if next_kind == 'research':
        contract = (
            'Continue evidence research only. Preserve all existing source records and authored正文; append new verified '
            'evidence/candidates instead of rewriting prior evidence. Return at least two distinct eligible topic candidates. '
            'Every source must satisfy real_video_agent.episode.evidence_map schema; original HTTPS pages must be read, '
            'with author, title, kind, summary, retrieved_at, tool_reference and original_page_read. Do not fabricate '
            'sources, success, screenshots, or controller state. The normal controller selection gate remains authoritative.')
        if audio:
            contract += (' A current approved audio packet is bound below. Preserve its script, timing, narration bytes, '
                         'and approval record unchanged during research; report blocked if that cannot be maintained.')
    elif next_kind == 'supplement':
        contract = (
            'Supplement only the concrete material/evidence gap reported below. Preserve existing sources and all authored '
            '正文. Do not rewrite brief.json, script.json, approved narration, or audio-review records. Add independently '
            'verified evidence using the existing evidence_map schema; do not loop footage or weaken validation.')
        if audio:
            contract += (' A current human-approved audio packet is bound below. Keep its script, timing, narration bytes, '
                         'and approval record unchanged; if preserving them is impossible, stop and report blocked.')
    else:
        raise ValueError('Unsupported continuation job kind')
    continuation = {'id': plan_id, 'previous_job_id': job['id'],
                    'blocked_report': report_path.relative_to(root).as_posix(),
                    'blocked_report_sha256': digest(report_path),
                    'classification': report['classification'],
                    'specific_gap': summary, 'preserve_existing_sources': True,
                    'approved_audio': audio}
    return {'continuation': continuation, 'contract': contract}


def propose(project, report_path):
    """Build a reviewable continuation plan from the current blocked attempt."""
    root = Path(project).resolve()
    state_path = root / 'flow/state.json'
    state = a.read(state_path)
    job = state.get('pending')
    if not isinstance(job, dict) or job.get('kind') not in KINDS or not ID.fullmatch(str(job.get('id', ''))):
        raise ValueError('Continuation requires a current pending research, draft, inspect, or supplement job')
    attempt_path = _inside(root, report_path, 'Blocked report')
    expected_parent = (root / 'flow/worker-attempts' / job['id']).resolve()
    if (attempt_path.name != 'attempt.json' or attempt_path.parent.parent.resolve() != expected_parent
            or not attempt_path.is_file()):
        raise ValueError('Report must be an attempt.json for the current pending job')
    report = a.read(attempt_path)
    pending_sha = _current_job(root, job)
    if (report.get('status') != 'blocked' or report.get('classification') not in ELIGIBLE
            or report.get('pending_sha256') != pending_sha
            or report.get('controller_sha256') != digest(state_path)
            or report.get('timed_out') is True):
        raise ValueError('Only a current evidence/material shortage report can continue')
    summary = report.get('summary')
    generic_reports = {'not enough evidence', 'insufficient evidence', 'evidence is insufficient',
                       'not enough material', 'material shortage', 'need more research'}
    normalized_summary = re.sub(r'[.!?。！？\s]+$', '', summary.strip().lower()) if isinstance(summary, str) else ''
    if (not isinstance(summary, str) or len(summary.strip()) < 24 or len(summary.split()) < 5
            or normalized_summary in generic_reports):
        raise ValueError('Blocked report must describe a specific evidence or material gap')
    request_path = root / f'flow/jobs/{job["id"]}-request.json'
    if not request_path.is_file() or a.read(request_path) != job:
        raise ValueError('Original pending request is missing or changed')

    if job['kind'] in ('draft', 'inspect'):
        next_kind = 'supplement'
    elif report['classification'] == 'material_shortage' and job['kind'] == 'supplement':
        next_kind = 'supplement'
    else:
        next_kind = 'research'
    rounds = state.get('rounds', {})
    used = rounds.get(next_kind, 0)
    maximum = state.get('max_rounds')
    if type(used) is not int or type(maximum) is not int or used >= maximum:
        raise ValueError(f'{next_kind} continuation would exceed the existing max_rounds budget')
    audio = _audio_snapshot(root)
    inputs = {'state_sha256': digest(state_path), 'pending_job_sha256': pending_sha,
              'old_request_sha256': digest(request_path), 'blocked_report_sha256': digest(attempt_path),
              'approved_audio': audio, 'source_files': _source_snapshot(root)}
    seed = {'schema': 'automation-continuation-plan/v1', 'project': str(root),
            'previous_job_id': job['id'], 'previous_kind': job['kind'],
            'report_path': attempt_path.relative_to(root).as_posix(),
            'classification': report['classification'], 'specific_gap': summary.strip(),
            'next_kind': next_kind, 'rounds_before': dict(rounds), 'max_rounds': maximum,
            'inputs': inputs}
    seed['payload'] = _make_payload(root, state, job, report, attempt_path, next_kind, '', audio)
    plan_id = a.fingerprint(seed)
    seed['plan_id'] = plan_id
    seed['payload']['continuation']['id'] = plan_id
    return seed


def _verify_plan(project, plan):
    root = Path(project).resolve()
    if not isinstance(plan, dict) or plan.get('schema') != 'automation-continuation-plan/v1' or plan.get('project') != str(root):
        raise ValueError('Invalid continuation plan')
    core = copy.deepcopy({k: v for k, v in plan.items() if k != 'plan_id'})
    core['payload']['continuation']['id'] = ''
    if plan.get('plan_id') != a.fingerprint(core):
        raise ValueError('Continuation plan fingerprint mismatch')
    report_path = _inside(root, plan.get('report_path', ''), 'Blocked report')
    if not report_path.is_file() or digest(report_path) != plan['inputs']['blocked_report_sha256']:
        raise ValueError('Blocked report changed after proposal')
    request = root / f'flow/jobs/{plan["previous_job_id"]}-request.json'
    if not request.is_file() or digest(request) != plan['inputs']['old_request_sha256']:
        raise ValueError('Original pending request changed after proposal')
    return root, report_path


def _continuation_requests(root, plan_id):
    found = []
    for path in (root / 'flow/jobs').glob('*-request.json'):
        try:
            job = a.read(path)
        except (OSError, ValueError):
            continue
        if (job.get('payload') or {}).get('continuation', {}).get('id') == plan_id:
            found.append((path, job))
    if len(found) > 1:
        raise ValueError('More than one request exists for this continuation; inspect preserved evidence')
    return found[0] if found else None


def _validate_new_job(job, plan):
    continuation = (job.get('payload') or {}).get('continuation') or {}
    required = {'id': plan['plan_id'], 'previous_job_id': plan['previous_job_id'],
                'blocked_report': plan['report_path'],
                'blocked_report_sha256': plan['inputs']['blocked_report_sha256'],
                'classification': plan['classification'], 'specific_gap': plan['specific_gap']}
    if job.get('kind') != plan['next_kind'] or any(continuation.get(k) != v for k, v in required.items()):
        raise ValueError('Continuation request no longer matches its bounded report and plan')


def apply(project, plan):
    """Create exactly one fresh pending job; idempotently recover interrupted writes."""
    root, report_path = _verify_plan(project, plan)
    ledger = root / f'flow/continuations/{plan["plan_id"]}.json'
    state_path = root / 'flow/state.json'
    if ledger.is_file():
        record = a.read(ledger)
        if record.get('plan_sha256') != a.fingerprint(plan):
            raise ValueError('Continuation ledger differs from the proposed plan')
        if record.get('status') == 'applied':
            request = root / f'flow/jobs/{record["new_job_id"]}-request.json'
            if not request.is_file() or digest(request) != record.get('new_request_sha256'):
                raise ValueError('Applied continuation request changed or disappeared')
            return record
    else:
        state = a.read(state_path)
        if digest(state_path) != plan['inputs']['state_sha256']:
            raise ValueError('Controller changed after continuation proposal')
        job = state.get('pending')
        if (not job or job.get('id') != plan['previous_job_id']
                or a.fingerprint(job) != plan['inputs']['pending_job_sha256']):
            raise ValueError('Blocked job is no longer the exact pending job')
        if state.get('rounds') != plan['rounds_before'] or state.get('max_rounds') != plan['max_rounds']:
            raise ValueError('Round budget changed after continuation proposal')
        report = a.read(report_path)
        if report.get('status') != 'blocked' or report.get('classification') not in ELIGIBLE:
            raise ValueError('Blocked report no longer qualifies for continuation')
        ledger.parent.mkdir(parents=True, exist_ok=True)
        record = {'schema': 'automation-continuation-record/v1', 'plan_sha256': a.fingerprint(plan),
                  'plan': plan, 'status': 'preparing', 'original_state': state}
        write_json(ledger, record)

    _verify_source_snapshot(root, plan)
    if plan['inputs'].get('approved_audio'):
        current = _audio_snapshot(root)
        if current != plan['inputs']['approved_audio']:
            raise ValueError('Approved audio changed after continuation proposal')
    existing = _continuation_requests(root, plan['plan_id'])
    if existing:
        _, new_job = existing
        _validate_new_job(new_job, plan)
        state = a.read(state_path)
        pending = state.get('pending') or {}
        if pending == new_job:
            expected_rounds = dict(plan['rounds_before'])
            expected_rounds[plan['next_kind']] = expected_rounds.get(plan['next_kind'], 0) + 1
            if (state.get('status') != 'awaiting_agent_tools' or state.get('stage') != plan['next_kind']
                    or state.get('rounds') != expected_rounds or state.get('max_rounds') != plan['max_rounds']):
                raise ValueError('Persisted continuation state differs from its request')
        else:
            if (pending.get('id') != plan['previous_job_id']
                    or digest(state_path) != plan['inputs']['state_sha256']):
                raise ValueError('Interrupted continuation no longer matches the original controller state')
            state['rounds'] = dict(plan['rounds_before'])
            state['rounds'][plan['next_kind']] = state['rounds'].get(plan['next_kind'], 0) + 1
            state['pending'] = new_job
            state['status'] = 'awaiting_agent_tools'
            state['stage'] = plan['next_kind']
            autopilot.save(root, state, '恢复中断的自动补搜请求', continuation_id=plan['plan_id'],
                           previous_job_id=plan['previous_job_id'], job_id=new_job['id'])
    else:
        state = a.read(state_path)
        if digest(state_path) != plan['inputs']['state_sha256']:
            raise ValueError('Controller changed before continuation request creation')
        if plan['inputs'].get('approved_audio') and _audio_snapshot(root) != plan['inputs']['approved_audio']:
            raise ValueError('Approved audio changed before continuation request creation')
        state['pending'] = None
        state['status'] = 'running'
        state['stage'] = plan['next_kind']
        payload = dict(plan['payload'])
        payload['continuation']['id'] = plan['plan_id']
        new_state = autopilot.request(root, state, plan['next_kind'], payload)
        new_job = new_state.get('pending')
        if not new_job or new_job['kind'] != plan['next_kind']:
            raise ValueError('Continuation exceeded existing round budget; no job was created')
        _validate_new_job(new_job, plan)

    record.update(status='applied', new_job_id=new_job['id'], new_kind=new_job['kind'],
                  new_request_sha256=digest(root / f'flow/jobs/{new_job["id"]}-request.json'))
    write_json(ledger, record)
    return record
