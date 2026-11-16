"""Private run ledger, not a timer, publisher, editorial reviewer or executor.

One durable ledger prevents concurrent/repeated execution of an edition. Callers
must record an attempt BEFORE external effects, then retain its receipt. Unknown
outcomes remain blocked until explicitly reconciled; this module never retries.
"""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import re
from uuid import uuid4
from zoneinfo import ZoneInfo

from .automation import locked, read, write

SCHEMA = 'briefing-runs/v1'
STAGES = ('research', 'script', 'audio', 'visuals', 'render', 'review', 'delivery')
CATEGORIES = {'network', 'credentials', 'materials', 'validation', 'unknown_outcome'}
SHA = re.compile(r'^[a-f0-9]{64}$')
IDENT = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}$')


def _instant(value=None):
    value = value or datetime.now(timezone.utc)
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if value.tzinfo is None:
        raise ValueError('Aware timestamp required')
    return value


def run_identity(edition, at=None):
    if edition not in ('morning', 'evening'):
        raise ValueError('Choose morning or evening explicitly')
    local = _instant(at).astimezone(ZoneInfo('Asia/Shanghai'))
    return f'{local.date().isoformat()}-{edition}'


def _id(value):
    if not isinstance(value, str) or not IDENT.fullmatch(value):
        raise ValueError('Invalid identifier')
    return value


def _state(root):
    path = root/'ledger.json'
    state = read(path) if path.exists() else {'schema': SCHEMA, 'runs': {}, 'events': {}}
    if state.get('schema') != SCHEMA:
        raise ValueError('Unsupported ledger schema')
    return state


def _mutate(root, fn):
    root = Path(root).resolve()
    with locked(root/'ledger.lock'):
        state = _state(root)
        result = fn(state)
        write(root/'ledger.json', state)
        return deepcopy(result)


def snapshot(root):
    root = Path(root).resolve()
    with locked(root/'ledger.lock'):
        return deepcopy(_state(root))


def ensure_run(root, edition, at=None):
    instant = _instant(at)
    identity = run_identity(edition, instant)
    def change(state):
        if identity in state['runs']:
            return dict(created=False, run=state['runs'][identity])
        row = {'id': identity, 'edition': edition, 'timezone': 'Asia/Shanghai',
               'created_at': instant.isoformat(), 'status': 'ready',
               'scheduled': False, 'published': False, 'attempts': [], 'stories': [],
               'notification_required': False}
        state['runs'][identity] = row
        return dict(created=True, run=row)
    return _mutate(root, change)


def select_stories(root, run_id, candidates):
    """Dedup semantic event IDs supplied by the researcher, not title/URL guesses.

    Changed content requires a distinct digest AND a sourced update note. This
    checks a claim's shape, not whether an editorial update is truly substantive.
    Prior incomplete runs reserve events to prevent parallel repeated coverage.
    """
    def change(state):
        row = state['runs'][run_id]
        if (row['status'] != 'ready'
                or any(a['stage'] != 'research' for a in row['attempts'])):
            raise ValueError('Selection is immutable after production begins')
        selected, rejected, seen = [], [], set()
        for raw in candidates:
            event = _id(raw['event_id']); content = raw['content_sha256']
            if not isinstance(content, str) or not SHA.fullmatch(content):
                raise ValueError('Content SHA-256 required')
            story = {'event_id': event, 'content_sha256': content,
                     'update_note': str(raw.get('update_note', '')).strip(),
                     'source_ids': [_id(x) for x in raw.get('source_ids', [])]}
            if not story['source_ids']:
                raise ValueError('Attributable source identifiers required')
            reason = None
            if event in seen:
                reason = 'duplicate_in_edition'
            seen.add(event)
            prior = state['events'].get(event)
            reserved = [r['id'] for r in state['runs'].values() if r['id'] != run_id
                        and r['status'] != 'complete'
                        and any(s['event_id'] == event for s in r['stories'])]
            if not reason and reserved:
                reason = 'reserved_by_incomplete_run'
            if not reason and prior:
                if prior['content_sha256'] == content:
                    reason = 'already_covered'
                elif not story['update_note']:
                    reason = 'update_requires_explanation'
                else:
                    story['updates_run_id'] = prior['run_id']
            if reason:
                rejected.append({'event_id': event, 'reason': reason})
            else:
                selected.append(story)
        row['stories'] = selected
        row['selection_rejections'] = rejected
        return {'selected': selected, 'rejected': rejected,
                'minimum_met': len(selected) >= 5}
    return _mutate(root, change)


def begin_attempt(root, run_id, stage, *, may_have_external_effects=False):
    if stage not in STAGES:
        raise ValueError('Unknown stage')
    if type(may_have_external_effects) is not bool:
        raise ValueError('Explicit effects flag required')
    def change(state):
        row = state['runs'][run_id]
        if row['status'] != 'ready':
            raise ValueError('Run is not ready; inspect and reconcile it first')
        if stage != 'research' and len(row['stories']) < 5:
            raise ValueError('Insufficient selected stories; do not pad')
        completed = {a['stage'] for a in row['attempts'] if a['status'] == 'succeeded'}
        expected = next((s for s in STAGES if s not in completed), None)
        if stage != expected:
            raise ValueError('Stage already completed or earlier stage incomplete')
        attempt = {'id': uuid4().hex, 'stage': stage, 'status': 'running',
                   'started_at': _instant().isoformat(),
                   'may_have_external_effects': may_have_external_effects}
        row['attempts'].append(attempt); row['status'] = 'running'
        return attempt
    return _mutate(root, change)


def finish_attempt(root, run_id, attempt_id, *, receipt_sha256):
    """Receipt identifies actual immutable results; caller verifies artifact bytes."""
    if not isinstance(receipt_sha256, str) or not SHA.fullmatch(receipt_sha256):
        raise ValueError('Current result receipt SHA-256 required')
    def change(state):
        row = state['runs'][run_id]; attempt = row['attempts'][-1]
        if attempt['id'] != attempt_id or attempt['status'] != 'running':
            raise ValueError('Stale or non-running attempt')
        attempt.update(status='succeeded', receipt_sha256=receipt_sha256,
                       finished_at=_instant().isoformat())
        row['status'] = 'ready'; row['notification_required'] = False
        if attempt['stage'] == STAGES[-1]:
            row['status'] = 'complete'
            for story in row['stories']:
                state['events'][story['event_id']] = {
                    'content_sha256': story['content_sha256'], 'run_id': run_id}
        return row
    return _mutate(root, change)


def fail_attempt(root, run_id, attempt_id, category, *, effects_known_absent=False):
    """Never persist raw errors/credentials. All failures stop; no automatic retry."""
    if category not in CATEGORIES or type(effects_known_absent) is not bool:
        raise ValueError('Known category and explicit outcome flag required')
    def change(state):
        row = state['runs'][run_id]; attempt = row['attempts'][-1]
        if attempt['id'] != attempt_id or attempt['status'] != 'running':
            raise ValueError('Stale or non-running attempt')
        unknown = category == 'unknown_outcome' or (
            attempt['may_have_external_effects'] and not effects_known_absent)
        attempt.update(status='blocked_unknown' if unknown else 'failed',
                       category=category, effects_known_absent=effects_known_absent,
                       finished_at=_instant().isoformat())
        row.update(status=attempt['status'], notification_required=True)
        return row
    return _mutate(root, change)


def reconcile_no_effect(root, run_id, attempt_id, *, inspection_sha256):
    """One explicit inspected recovery. A running attempt may be a crashed process.

    The host must verify the old executor stopped and external effects absent.
    Never call this merely because a lease elapsed. Unknown successful output
    must instead be inspected and registered through reconcile_result.
    """
    if not isinstance(inspection_sha256, str) or not SHA.fullmatch(inspection_sha256):
        raise ValueError('Inspection evidence SHA-256 required')
    def change(state):
        row = state['runs'][run_id]; attempt = row['attempts'][-1]
        if attempt['id'] != attempt_id or attempt['status'] not in ('running', 'failed', 'blocked_unknown'):
            raise ValueError('Only current unfinished attempt may be reconciled')
        attempt.update(status='reconciled_no_effect', inspection_sha256=inspection_sha256,
                       reconciled_at=_instant().isoformat())
        row['status'] = 'ready'
        return row
    return _mutate(root, change)


def reconcile_result(root, run_id, attempt_id, *, receipt_sha256, inspection_sha256):
    """Reuse a verified result after uncertain interruption, without repeating it.

    Receipt is a digest of caller-verified artifacts/provider receipt, not a
    fabricated success. The inspection must establish no other live executor.
    This does not itself verify a provider or grant editorial/listening approval.
    """
    if any(not isinstance(x, str) or not SHA.fullmatch(x)
           for x in (receipt_sha256, inspection_sha256)):
        raise ValueError('Result and inspection SHA-256 required')
    def change(state):
        row = state['runs'][run_id]; attempt = row['attempts'][-1]
        if attempt['id'] != attempt_id or attempt['status'] not in ('running', 'blocked_unknown'):
            raise ValueError('Only current uncertain attempt may be resolved')
        attempt.update(status='succeeded', receipt_sha256=receipt_sha256,
                       inspection_sha256=inspection_sha256,
                       reconciled_at=_instant().isoformat())
        row.update(status='ready', notification_required=False)
        if attempt['stage'] == STAGES[-1]:
            row['status'] = 'complete'
            for story in row['stories']:
                state['events'][story['event_id']] = {
                    'content_sha256': story['content_sha256'], 'run_id': run_id}
        return row
    return _mutate(root, change)
