"""Build a bounded index of explicitly selected, verified local source downloads.

The index contains only provenance metadata and media hashes. Every use still
passes through verified_source_import, which rechecks the source bytes and the
original decode records before copying them into a new episode acquisition.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
from urllib.parse import parse_qsl, urlparse

from .download_support import write_json


SCHEMA = 'verified-source-cache-index/v1'
MAX_ENTRIES = 500
_SHA = re.compile(r'^[0-9a-f]{64}$')
_SECRET_QUERY = re.compile(r'(?:token|secret|auth|key|signature|^sig$|cookie|session|password|passwd)', re.I)


def _is_link_or_junction(path: Path) -> bool:
    if path.is_symlink():
        return True
    check = getattr(path, 'is_junction', None)
    return bool(check()) if check else False


def _plain(path: Path) -> bool:
    return not _is_link_or_junction(path)


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _secret_url(url: str) -> bool:
    return any(_SECRET_QUERY.search(key) for key, _ in parse_qsl(urlparse(url).query, keep_blank_values=True))


def _source_date(record: dict):
    metadata = record.get('extracted_metadata')
    value = metadata.get('upload_date') if isinstance(metadata, dict) else None
    if isinstance(value, str) and re.fullmatch(r'\d{8}', value):
        return f'{value[:4]}-{value[4:6]}-{value[6:]}'
    if isinstance(value, str) and len(value) <= 32:
        return value
    return None


def _verified_entry(attempt_path: Path):
    try:
        raw = attempt_path.read_bytes()
        record = json.loads(raw.decode('utf-8-sig'))
        if not isinstance(record, dict) or record.get('status') != 'downloaded_and_decode_verified':
            return None
        url = record.get('requested_url')
        if (not isinstance(url, str) or urlparse(url).scheme not in ('http', 'https')
                or not urlparse(url).netloc or _secret_url(url)):
            return None
        sha256 = record.get('sha256')
        if not isinstance(sha256, str) or not _SHA.fullmatch(sha256):
            return None
        decode = record.get('decode')
        if not isinstance(decode, dict) or decode.get('status') != 'passed':
            return None
        author, title = record.get('observed_author'), record.get('observed_title')
        duration = record.get('duration_seconds')
        if (not isinstance(author, str) or not author.strip() or len(author) > 500
                or not isinstance(title, str) or not title.strip() or len(title) > 1000
                or isinstance(duration, bool) or not isinstance(duration, (int, float))
                or duration <= 0):
            return None
        media = Path(record.get('file', ''))
        if not media.is_absolute():
            media = attempt_path.parent / media
        if _is_link_or_junction(media) or not media.resolve().is_relative_to(attempt_path.parent.resolve()):
            return None
        media = media.resolve()
        if (not media.is_file() or media.stat().st_size != record.get('size_bytes')
                or _sha(media) != sha256):
            return None
        return {
            'url': url,
            'source_attempt': str(attempt_path.resolve()),
            'attempt_sha256': hashlib.sha256(raw).hexdigest(),
            'recorded_sha256': sha256,
            'author': author.strip(), 'title': title.strip(),
            'date': _source_date(record),
            'recorded_at': record.get('started_utc'),
            'duration_seconds': float(duration),
            'revalidation_required_on_import': True,
        }
    except (OSError, ValueError, TypeError, KeyError):
        return None


def build_index(roots, out, *, max_entries: int = MAX_ENTRIES):
    """Scan only the supplied roots and write at most 500 bounded index entries.

    A single filesystem-entry budget bounds traversal work, including directories
    and non-attempt files. If exhausted, the index clearly reports truncation.
    """
    if isinstance(max_entries, bool) or not isinstance(max_entries, int) or not 1 <= max_entries <= MAX_ENTRIES:
        raise ValueError(f'max_entries must be between 1 and {MAX_ENTRIES}')
    if isinstance(roots, (str, Path)):
        roots = [roots]
    roots = list(roots)
    if not roots:
        raise ValueError('At least one explicit source project root is required')
    canonical_roots = []
    for value in roots:
        raw = Path(value).expanduser().absolute()
        if any(_is_link_or_junction(parent) for parent in (raw, *raw.parents)):
            raise ValueError('Source roots may not traverse a symlink or junction')
        root = raw.resolve()
        if not root.is_dir():
            raise ValueError(f'Explicit source root is not a directory: {root}')
        canonical_roots.append(root)
    canonical_roots = sorted(set(canonical_roots), key=lambda p: str(p).casefold())

    entries = []
    scanned = 0
    truncated = False
    stack = list(reversed(canonical_roots))
    while stack and not truncated:
        current = stack.pop()
        if _is_link_or_junction(current):
            continue
        try:
            with os.scandir(current) as children:
                for child in children:
                    scanned += 1
                    if scanned > max_entries:
                        truncated = True
                        break
                    path = Path(child.path)
                    if child.is_symlink() or _is_link_or_junction(path):
                        continue
                    try:
                        if child.is_dir(follow_symlinks=False):
                            stack.append(path)
                        elif child.name == 'attempt.json' and child.is_file(follow_symlinks=False):
                            entry = _verified_entry(path)
                            if entry:
                                entries.append(entry)
                    except OSError:
                        continue
        except OSError:
            continue
    result = {
        'schema': SCHEMA,
        'created_at': datetime.now(timezone.utc).isoformat(),
        'roots': [str(path) for path in canonical_roots],
        'entry_count': len(entries), 'entries_scanned': scanned,
        'truncated': truncated, 'entries': entries,
    }
    output = Path(out).expanduser().absolute()
    if _is_link_or_junction(output) or any(_is_link_or_junction(p) for p in output.parents):
        raise ValueError('Index output may not traverse a symlink or junction')
    write_json(output, result)
    return result


def find_exact(index_path, video_url):
    """Return one unambiguous exact-URL entry; never performs a lookup or fetch."""
    path = Path(index_path).expanduser().absolute()
    if any(_is_link_or_junction(parent) for parent in (path, *path.parents)):
        raise ValueError('Source cache index may not traverse a symlink or junction')
    index = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(index, dict) or index.get('schema') != SCHEMA or not isinstance(index.get('entries'), list):
        raise ValueError('Unsupported or invalid source cache index')
    matches = [entry for entry in index['entries']
               if isinstance(entry, dict) and entry.get('url') == video_url]
    if not matches:
        return None
    unique = {(entry.get('recorded_sha256'), entry.get('source_attempt'), entry.get('attempt_sha256'))
              for entry in matches}
    if len(unique) != 1:
        raise ValueError('More than one distinct verified cache candidate has this exact URL')
    entry = matches[0]
    if (entry.get('revalidation_required_on_import') is not True
            or not isinstance(entry.get('source_attempt'), str)
            or not isinstance(entry.get('attempt_sha256'), str)
            or not isinstance(entry.get('recorded_sha256'), str)
            or not _SHA.fullmatch(entry['recorded_sha256'])):
        raise ValueError('Cache index entry lacks required import bindings')
    return entry
