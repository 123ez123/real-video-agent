"""Evidence utilities; categories describe observed failures, not guessed causes."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


def write_json(path, value):
    path = Path(path)
    fd, temporary = tempfile.mkstemp(prefix='.record-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def classify_failure(exc, stage):
    message = str(exc).lower()
    if isinstance(exc, KeyboardInterrupt): return 'canceled'
    if isinstance(exc, FileNotFoundError) or any(t in message for t in ('no module named', 'ffmpeg not found', 'javascript runtime', 'js runtime', 'ejs component')):
        return 'tool_dependency'
    if any(t in message for t in ('certificate_verify_failed', 'certificate verify failed', 'ssl: certificate')):
        return 'tls_verification'
    if 'drm' in message: return 'drm_restricted'
    if any(t in message for t in ('sign in', 'log in', 'login required', 'authentication required', 'http error 401')):
        return 'authentication_required'
    if re.search(r'\b(403|429|451|567)\b', message) or any(t in message for t in ('forbidden', 'access denied', 'captcha', 'geo restricted', 'not available in your country')):
        return 'access_restriction'
    if isinstance(exc, subprocess.TimeoutExpired): return 'timeout'
    if any(t in message for t in ('timed out', 'connection reset', 'connection refused', 'name resolution', 'getaddrinfo', 'network is unreachable', 'urlopen error', 'remote end closed', 'unexpected_eof_while_reading', 'eof occurred in violation of protocol')):
        return 'network_error'
    if any(t in message for t in ('maximum', 'max-filesize', 'height cap', 'size limit', 'file is larger')):
        return 'resource_limit'
    if 'duration mismatch' in message or 'incomplete' in message: return 'incomplete_transfer'
    if stage in ('probe', 'decode'): return 'file_corruption'
    return 'unknown_extractor_error'


def run_logged(command, logfile, timeout):
    # Explicit UTF-8 prevents Windows locale-dependent child output failures.
    env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUTF8='1')
    try:
        result = subprocess.run(command, capture_output=True, text=True,
                                encoding='utf-8', errors='replace', env=env, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        text = lambda x: x.decode('utf-8', 'replace') if isinstance(x, bytes) else (x or '')
        Path(logfile).write_text(text(exc.stdout) + text(exc.stderr), encoding='utf-8')
        raise
    Path(logfile).write_text(result.stdout + result.stderr, encoding='utf-8')
    return result


def artifact_inventory(directory):
    result = []
    for path in sorted(Path(directory).glob('source.*')):
        if path.is_file() and not path.is_symlink() and path.suffix not in ('.json', '.log'):
            result.append({'file': str(path), 'size_bytes': path.stat().st_size, 'sha256': digest(path)})
    return result
