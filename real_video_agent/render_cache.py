"""Validated, per-output cache for expensive video renders.

The caller owns the signature contents (normally command, source hashes and
renderer version). This module adds integrity and media validation before an
entry can be reused.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile

from .download_support import digest


_CACHE_VERSION = 1
_CODE_IDENTITY_FILES = ('render_cache.py', 'minute_pipeline.py',
                        'editorial_design.py', 'closing_design.py', 'source_framing.py')
_SHA256_RE = re.compile(r'^[0-9a-f]{64}$')


def _signature_hash(signature: dict) -> str:
    if not isinstance(signature, dict):
        raise TypeError('signature must be a JSON object')
    payload = json.dumps(signature, ensure_ascii=False, sort_keys=True,
                         separators=(',', ':'), allow_nan=False).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


def _validate_media(path: Path) -> tuple[float, dict]:
    # Imported lazily so importing the cache does not eagerly load the full
    # editorial pipeline. These are the same probe/run helpers used there.
    from .minute_pipeline import probe, run

    media = probe(path)
    streams = media.get('streams', [])
    video = next((s for s in streams if s.get('codec_type') == 'video'), None)
    try:
        duration = float(media.get('format', {}).get('duration'))
    except (TypeError, ValueError):
        duration = float('nan')
    if not math.isfinite(duration) or duration <= 0 or video is None:
        raise ValueError(f'Output is not a valid video with a positive duration: {path}')

    # Force a complete first decode. ffprobe alone accepts truncated/corrupt
    # containers, so no result is cached until ffmpeg decodes all video frames.
    run(['ffmpeg', '-v', 'error', '-xerror', '-i', path, '-map', '0:v:0',
         '-f', 'null', '-'])
    return duration, media


def _read_cache(sidecar: Path):
    try:
        return json.loads(sidecar.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None


def _valid_cache_record(record, signature_sha256: str) -> bool:
    return (isinstance(record, dict)
            and type(record.get('version')) is int
            and record.get('version') == _CACHE_VERSION
            and record.get('signature_sha256') == signature_sha256
            and isinstance(record.get('signature_sha256'), str)
            and _SHA256_RE.fullmatch(record['signature_sha256']) is not None
            and isinstance(record.get('sha256'), str)
            and _SHA256_RE.fullmatch(record['sha256']) is not None
            and isinstance(record.get('duration'), (int, float))
            and not isinstance(record.get('duration'), bool)
            and math.isfinite(record['duration']) and record['duration'] > 0)


def signature_for_command(args, *, cwd=None) -> dict:
    """Build a render signature from argv, every ``-i`` file, and renderer code.

    Missing/non-file inputs fail loudly rather than producing an incomplete
    signature. ``cwd`` should match the working directory used to run argv.
    """
    # Match minute_pipeline.run's actual subprocess serialization: seeking and
    # frame limits are numbers until that boundary, while inputs may be Paths.
    argv = [str(arg) for arg in args]
    base = Path(cwd) if cwd is not None else Path.cwd()
    inputs = []
    for index, token in enumerate(argv[:-1]):
        if token != '-i':
            continue
        raw_path = Path(argv[index + 1])
        input_path = raw_path if raw_path.is_absolute() else base / raw_path
        if not input_path.is_file():
            raise FileNotFoundError(f'Command input after -i is not a file: {input_path}')
        inputs.append({'argument_index': index + 1,
                       'path': str(input_path.resolve()),
                       'sha256': digest(input_path)})

    package_dir = Path(__file__).resolve().parent
    code = {name: digest(package_dir / name) for name in _CODE_IDENTITY_FILES}
    return {'argv': argv, 'inputs': inputs, 'code_sha256': code}


def _write_cache_atomic(sidecar: Path, record: dict) -> None:
    fd, temporary = tempfile.mkstemp(prefix=f'.{sidecar.name}.', suffix='.tmp',
                                     dir=sidecar.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as stream:
            json.dump(record, stream, ensure_ascii=False, sort_keys=True,
                      indent=2, allow_nan=False)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, sidecar)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def cached_render(path, signature: dict, render) -> dict:
    """Render ``path`` unless a matching, integrity-checked video is cached.

    ``render`` is called as ``render(Path(path))``. Failed render or validation
    removes the sidecar, so a partial artifact can never count as a cache hit.
    """
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    sidecar = output.with_name(output.name + '.render-cache.json')
    signature_sha256 = _signature_hash(signature)

    record = _read_cache(sidecar)
    if _valid_cache_record(record, signature_sha256):
        try:
            actual_sha = digest(output)
            if actual_sha == record.get('sha256'):
                return {'cache_hit': True, 'sha256': actual_sha,
                        'duration': record['duration'], 'signature_sha256': signature_sha256}
        except OSError:
            pass

    # Invalidate before invoking arbitrary render code. If it crashes or is
    # interrupted, even an old output cannot be mistaken for a valid entry.
    sidecar.unlink(missing_ok=True)
    try:
        render(output)
        if not output.is_file() or output.stat().st_size == 0:
            raise ValueError(f'Render did not produce a non-empty file: {output}')
        duration, _ = _validate_media(output)
        output_sha256 = digest(output)
        _write_cache_atomic(sidecar, {'version': _CACHE_VERSION,
                                      'signature_sha256': signature_sha256,
                                      'sha256': output_sha256,
                                      'duration': duration})
    except BaseException:
        sidecar.unlink(missing_ok=True)
        raise
    return {'cache_hit': False, 'sha256': output_sha256,
            'duration': duration, 'signature_sha256': signature_sha256}
