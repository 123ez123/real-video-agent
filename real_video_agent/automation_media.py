"""Send version-bound audio previews to the already configured Feishu owner.

Optional and explicitly enabled in private runtime config. No credentials are
copied into episode files; only the configured bot sends, never the user identity.
"""
from pathlib import Path
import json
import os
import subprocess
import uuid

from . import automation as a


def send_audio(root, row, project):
    cfg = a.config(root)
    if not cfg.get('feishu_media_enabled'):
        return {'enabled': False}
    project = Path(project).resolve()
    from .editorial_gates import audio_packet
    packet = audio_packet(project)
    binding = packet['sha256']
    folder = project/'voice/feishu'
    folder.mkdir(parents=True, exist_ok=True)
    if not folder.resolve().is_relative_to(project):
        raise ValueError('Feishu audio preview directory escapes project')
    media = folder/f'{binding}.opus'
    record = folder/f'{binding}.json'
    if media.is_symlink() or record.is_symlink():
        raise ValueError('Feishu audio preview or receipt may not be a symlink')
    if record.exists():
        old = a.read(record)
        if (old.get('sent') is not True or old.get('audio_binding') != binding or
                old.get('wav_sha256') != packet['inputs']['voice/narration.wav'] or
                old.get('opus_sha256') != a.sha(media)):
            raise ValueError('Feishu audio preview changed; preserve and inspect')
        return old
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    def run(args):
        return subprocess.run([str(x) for x in args], cwd=project, check=True,
            capture_output=True, text=True, encoding='utf-8', errors='replace',
            timeout=180, creationflags=flags)
    wav = project/'voice/narration.wav'
    if a.sha(wav) != packet['inputs']['voice/narration.wav']:
        raise ValueError('Narration changed before Feishu preview encoding')
    # No successful receipt means any existing Opus is unbound evidence, even
    # if its duration and decoding look fine. Recreate from the current WAV.
    temporary = folder/f'{binding}.working-{uuid.uuid4().hex}.opus'
    run(['ffmpeg', '-v', 'error', '-n', '-i', wav,
         '-c:a', 'libopus', '-b:a', '96k', temporary])
    run(['ffmpeg', '-v', 'error', '-xerror', '-i', temporary, '-f', 'null', '-'])
    probe = json.loads(run(['ffprobe', '-v', 'error', '-show_format', '-of', 'json', temporary]).stdout)
    if abs(float(probe['format']['duration'])-packet['audio_seconds']) > .15:
        raise ValueError('Feishu preview duration differs from approved input')
    if (a.sha(wav) != packet['inputs']['voice/narration.wav'] or
            audio_packet(project)['sha256'] != binding):
        raise ValueError('Narration inputs changed during Feishu preview encoding')
    # Failed work files remain available for inspection. Only a verified fresh
    # encode replaces the public preview; keep the old unbound bytes as well.
    if media.exists():
        orphan = folder/f'{binding}.orphan-{uuid.uuid4().hex}.opus'
        media.rename(orphan)
    temporary.replace(media)
    channel = a.read(Path(cfg['hub_home'])/'config.json')['channels']['feishu']
    result = json.loads(run([channel['lark'], 'im', '+messages-send', '--as', 'bot',
        '--user-id', channel['user'], '--audio', media.relative_to(project).as_posix(),
        '--idempotency-key', 'ez-audio-'+binding[:40]]).stdout)
    if result.get('code') not in (None, 0):
        raise ValueError('Feishu media send was not accepted')
    saved = dict(audio_binding=binding, wav_sha256=packet['inputs']['voice/narration.wav'],
                 opus_sha256=a.sha(media), media=media.relative_to(project).as_posix(),
                 sent_at=a.now(), duration_seconds=packet['audio_seconds'], speed=1.0,
                 receiver='configured_authorized_owner', sent=True)
    a.write(record, saved)
    return saved


def send_delivery(root, row, project, binding):
    """Deliver verified preview assets before asking the owner to accept them."""
    cfg = a.config(root)
    if not cfg.get('feishu_media_enabled'):
        return {'enabled': False}
    from .platform_packaging import safe_file
    project = Path(project).resolve()
    if binding.get('manifest') not in binding.get('files', {}):
        raise ValueError('Delivery manifest is not hash-bound')
    # Validate the whole package before any external side effect.
    for name, expected in binding['files'].items():
        if a.sha(safe_file(project, name)) != expected:
            raise ValueError('Delivery asset changed before Feishu preview')
    manifest = a.read(safe_file(project, binding['manifest']))
    video = 'rendered/one-minute-final.mp4'
    images = list(dict.fromkeys(c['path'] for item in manifest['platforms'].values() for c in item['covers']))
    if video not in binding['files'] or not images or any(p not in binding['files'] for p in images):
        raise ValueError('Delivery preview assets are not bound to reviewed package')
    message = ['EZ 本次交付素材（尚未发布）', '封面为 GPT 概念插画，正文使用已核验原片。']
    for platform, item in manifest['platforms'].items():
        message.extend(['', platform, item['recommended_title'], item['description']])
    payloads = [['--video', video, '--video-cover', images[0]],
                *[['--image', name] for name in images], ['--text', '\n'.join(message)]]
    channel = a.read(Path(cfg['hub_home'])/'config.json')['channels']['feishu']
    folder = project/'packaging/feishu'; folder.mkdir(parents=True, exist_ok=True)
    sent = []
    for payload in payloads:
        identity = a.fingerprint({'episode': row['id'], 'binding': binding, 'payload': payload})
        record = folder/f'{identity}.json'
        if record.exists():
            old = a.read(record)
            if old.get('binding') != identity or old.get('sent') is not True:
                raise ValueError('Feishu delivery receipt differs; preserve and inspect')
            sent.append(old); continue
        run = subprocess.run([channel['lark'], 'im', '+messages-send', '--as', 'bot',
            '--user-id', channel['user'], *payload, '--idempotency-key', 'ez-out-'+identity[:40]],
            cwd=project, check=True, capture_output=True, text=True, encoding='utf-8',
            errors='replace', timeout=180,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        response = json.loads(run.stdout)
        if response.get('code') not in (None, 0):
            raise ValueError('Feishu delivery preview was not accepted')
        saved = dict(binding=identity, sent=True, sent_at=a.now(), kind=payload[0],
                     receiver='configured_authorized_owner')
        a.write(record, saved); sent.append(saved)
    return {'enabled': True, 'sent_count': len(sent)}
