"""Bounded recovery of already-dispatched work; never a production scheduler."""
from datetime import datetime, timedelta, timezone
import socket
import subprocess
import urllib.error

from . import automation as a


def classify(error):
    if isinstance(error, FileNotFoundError):
        return 'dependency', False
    if isinstance(error, urllib.error.HTTPError):
        if error.code in (401, 403):
            return 'authentication_or_access', False
        return ('network_transient', True) if error.code in (408, 429, 500, 502, 503, 504) else ('http_error', False)
    if isinstance(error, (subprocess.TimeoutExpired, TimeoutError, socket.timeout)):
        return 'outcome_unknown_timeout', False
    if isinstance(error, urllib.error.URLError):
        return 'network_transient', True
    if isinstance(error, (ValueError, KeyError, TypeError)):
        return 'validation', False
    return 'execution', False


def retry(root, row, category, *, current=None, safe_checkpoint=False):
    """Only side-effect-safe checkpoints can be replayed after network failure."""
    cfg = a.config(root)
    if not cfg.get('recovery_enabled') or category not in ('network_transient','rate_limit'):
        return False
    # Model/TTS timeouts are never silently retried. Remote preview delivery uses
    # the existing per-payload idempotency receipt and the same version binding.
    if not safe_checkpoint and row.get('stage') not in ('audio_review', 'delivery_confirmation'):
        return False
    count = row.get('recovery_attempts', 0)
    limit = cfg.get('max_recovery_attempts', 2)
    if count >= limit:
        return False
    stamp = current or datetime.now(timezone.utc)
    row['recovery_attempts'] = count + 1
    row['recovery'] = {
        'category': category, 'attempt': count + 1,
        'due_at': (stamp + timedelta(seconds=min(300, 15 * 2**count))).isoformat(),
        'event_id': f'{row["id"]}:recovery:{count + 1}:{a.fingerprint(row.get("decision"))[:16]}',
        'dispatch': 'pending',
    }
    a.save(root, row, '短暂网络故障，保留当前版本并等待有上限的重试',
           status='retry_wait', reason=category)
    return True


def tick(root, *, current=None):
    """Replay durable outboxes only. Waiting for a person is never runnable."""
    cfg = a.config(root)
    if not cfg.get('recovery_enabled'):
        return []
    stamp = current or datetime.now(timezone.utc)
    actions = []
    for pending in sorted((root/'event-outbox').glob('*/*.json')):
        try:
            out=a.read(pending)
            if out.get('status')!='pending':continue
            event=out['event'];episode_id=a.checked_id(event['subject'])
            row=a.read(root/'jobs'/f'{episode_id}.json')
            if row['status'] in a.TERMINAL:continue
            a.emit(root,episode_id,event['id'])
            actions.append({'id':episode_id,'event_id':event['id'],'dispatched':True})
        except (OSError,ValueError,KeyError):
            continue
    for path in sorted((root/'jobs').glob('*.json')):
        episode_id = path.stem
        try:
            with a.locked(root/'locks'/f'{a.checked_id(episode_id)}.lock'):
                row = a.read(path)
                dispatch = row.get('host_dispatch', {})
                if row.get('status') == 'queued' and dispatch.get('status') == 'pending':
                    event_id = dispatch['event_id']
                elif row.get('status') == 'retry_wait':
                    recovery = row.get('recovery', {})
                    if not recovery or datetime.fromisoformat(recovery['due_at']) > stamp:
                        continue
                    event_id = recovery['event_id']
                else:
                    continue
            # Release the lock before dispatch: the hub may start immediately.
            a.emit(root, episode_id, event_id)
            actions.append({'id': episode_id, 'event_id': event_id, 'dispatched': True})
            try:
                with a.locked(root/'locks'/f'{episode_id}.lock'):
                    row = a.read(path)
                    if row.get('host_dispatch', {}).get('event_id') == event_id:
                        row['host_dispatch']['status'] = 'sent'
                    if row.get('recovery', {}).get('event_id') == event_id:
                        row['recovery']['dispatch'] = 'sent'
                        if row['status'] == 'retry_wait':
                            row['status'] = 'queued'
                    a.save(root, row, '已重发持久化事件；后续按当前版本继续')
            except OSError:
                pass  # Same event ID is safe to send again if the worker owns it.
        except (OSError, ValueError, KeyError):
            # Keep durable pending events. A temporary hub outage cannot erase work.
            continue
    return actions
