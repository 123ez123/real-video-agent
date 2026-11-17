"""Read-only local briefing preflight. Never synthesizes, renders or approves.

This checks the CURRENT Python interpreter and local tools, not a remote worker.
Credentials are checked locally; their value and exception details are never
included. Local success is not provider availability or production readiness.
"""
import argparse
from datetime import datetime, timezone
import importlib
import json
import subprocess
import sys


def _command(args):
    return subprocess.run(args, check=True, capture_output=True, text=True,
                          timeout=15).stdout


def _dependencies():
    for module in ('numpy', 'PIL.Image', 'jieba',
                   'real_video_agent.briefing_workflow',
                   'real_video_agent.audio_workflow',
                   'real_video_agent.briefing_film',
                   'real_video_agent.briefing_continuous_motion'):
        importlib.import_module(module)


def _voice():
    from .voice_selection import selected_voice_config
    selected_voice_config()  # Validate free model and selected narrator, not an API call.


def _credentials():
    from .fish_voice import api_key
    api_key()  # Never print or retain the returned secret.


def _font():
    from .font_resolver import resolve_font
    from PIL import ImageFont
    for bold in (False, True):
        ImageFont.truetype(resolve_font(bold), 28)


def _ffmpeg():
    _command(['ffprobe', '-v', 'error', '-version'])
    encoders = _command(['ffmpeg', '-hide_banner', '-encoders'])
    for encoder in ('libx264', 'aac', 'libmp3lame'):
        if not any(len(parts := row.split()) > 1 and parts[1] == encoder
                   for row in encoders.splitlines()):
            raise ValueError('Required encoder missing')
    filters = _command(['ffmpeg', '-hide_banner', '-filters'])
    if not any(len(parts := row.split()) > 1 and parts[1] == 'ass'
               for row in filters.splitlines()):
        raise ValueError('Required subtitle filter missing')


def inspect():
    checks = []
    for name, fn, next_step in (
        ('python_dependencies', _dependencies, 'Restore the complete project source and install its minute/preview extras in the production interpreter.'),
        ('selected_narrator', _voice, 'Restore and validate the selected narrator configuration; do not silently change voices or paid models.'),
        ('fish_credentials_present', _credentials, 'Provide FISH_API_KEY through the authorized process environment. Do not put it in source, reports or command-line arguments.'),
        ('chinese_fonts', _font, 'Install readable CJK fonts or configure REAL_VIDEO_FONT_REGULAR and REAL_VIDEO_FONT_BOLD.'),
        ('media_tool_capabilities', _ffmpeg, 'Install ffmpeg/ffprobe with libx264, AAC, MP3 and ASS subtitle support.'),
    ):
        try:
            fn()
            checks.append({'check': name, 'status': 'pass'})
        except Exception as exc:
            checks.append({'check': name, 'status': 'blocked',
                           'error_type': type(exc).__name__, 'next_step': next_step})
    blocked = [c['check'] for c in checks if c['status'] == 'blocked']
    return {'schema': 'briefing-preflight/v1',
            'checked_at': datetime.now(timezone.utc).isoformat(),
            'python_version': '.'.join(map(str, sys.version_info[:3])),
            'status': 'local_prerequisites_blocked' if blocked else 'local_prerequisites_passed',
            'checks': checks, 'blocked_checks': blocked,
            'provider_authentication_verified': False, 'network_verified': False,
            'sources_verified': False, 'actual_listening_verified': False,
            'actual_visual_review_verified': False, 'end_to_end_complete': False,
            'scheduled': False, 'published': False,
            'next_gate': 'Fresh source verification, actual independent editorial/final review, authorized TTS, material acquisition and current-output audiovisual review remain required.'}


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    report = inspect()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if report['blocked_checks'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
