"""Public official-page direct video workflow. Official identity and model claims
are reviewer assertions, never inferred from a URL or a successful download.
No browser automation, player deciphering, or access restriction bypass.
"""
from __future__ import annotations

import hashlib
import html
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
import time
from urllib.parse import urljoin, urlparse, urldefrag, quote
import urllib.request

from .core import PipelineError, safe_url, probe, sha, write_json, read_json
from .model_provenance import validate_model_provenance

PAGE_LIMIT = 5_000_000
MEDIA_LIMIT = 100_000_000
EXTENSIONS = {'.mp4', '.webm', '.mov', '.m4v'}


def checked_url(url, hosts):
    parsed = urlparse(url)
    if parsed.hostname not in hosts:
        raise PipelineError('URL host is outside the explicit allowed hosts')
    safe_url(url)
    return url


def bounded_fetch(url, hosts, limit, timeout=45):
    """Check all redirect destinations and bound bytes/time per request."""
    checked_url(url, hosts)
    class Redirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            checked_url(newurl, hosts)
            return super().redirect_request(req, fp, code, msg, headers, newurl)
    req = urllib.request.Request(url, headers={'User-Agent': 'RealVideoAgent/0.3 public demo review'})
    started = time.monotonic()
    with urllib.request.build_opener(Redirect()).open(req, timeout=timeout) as response:
        checked_url(response.url, hosts)
        chunks = []; size = 0
        while True:
            if time.monotonic() - started > timeout:
                raise PipelineError('Download exceeded elapsed time limit')
            chunk = response.read(min(65536, limit + 1 - size))
            if not chunk: break
            chunks.append(chunk); size += len(chunk)
            if size > limit: raise PipelineError('Download exceeds size limit')
        data = b''.join(chunks)
        return data, {'url': url, 'final_url': response.url, 'status': response.status,
                      'content_type': response.headers.get('Content-Type', ''),
                      'retrieved_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                      'sha256': hashlib.sha256(data).hexdigest(), 'bytes': size}


def managed(directory, name):
    directory = Path(directory).resolve()
    path = directory / name
    if Path(name).name != name or path.is_symlink() or path.with_suffix(path.suffix+'.tmp').is_symlink():
        raise PipelineError('Unsafe managed output path')
    if not path.resolve().is_relative_to(directory): raise PipelineError('Output escaped directory')
    return path


def extract_media(page, base_url, media_hosts):
    found = []
    class Parser(HTMLParser):
        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            keys = ('src', 'data-src') if tag in ('video', 'source') else ('href',) if tag == 'a' else ()
            for key in keys:
                if attrs.get(key): found.append((attrs[key], tag+'.'+key))
            if tag == 'meta' and attrs.get('property', '').startswith('og:video') and attrs.get('content'):
                found.append((attrs['content'], 'og:video'))
    Parser().feed(page)
    # Static JSON/hydration direct URLs only; never evaluate script content.
    normalized = html.unescape(page).replace('\\/', '/').replace('\\u0026', '&').replace('\\"', '"')
    for match in re.finditer(r'''["']((?:https://|/)[^<>"'\r\n]+?\.(?:mp4|webm|mov|m4v)(?:\?[^<>"'\r\n]*)?)["']''', normalized, re.I):
        found.append((match.group(1), 'static embedded media URL'))
    candidates = []; seen = set()
    for raw, method in found:
        url = quote(urldefrag(urljoin(base_url, raw))[0], safe=":/?#[]@!$&'()*+,;=%")
        parsed = urlparse(url)
        if parsed.scheme != 'https' or parsed.hostname not in media_hosts or parsed.username or parsed.password:
            continue
        try:
            if parsed.port not in (None, 443): continue
        except ValueError: continue
        if Path(parsed.path).suffix.lower() not in EXTENSIONS or url in seen: continue
        seen.add(url)
        candidates.append({'id': hashlib.sha256(url.encode()).hexdigest()[:16], 'download_url': url,
                           'extraction_method': method, 'source_identity_reviewed': False,
                           'on_screen_result_reviewed': False, 'rights_cleared_for_publication': False})
    return candidates


def discover_official(page_url, directory, model, media_hosts=()):
    if not isinstance(model, str) or not model.strip(): raise PipelineError('Model label is required')
    host = urlparse(page_url).hostname
    hosts = sorted(set([host] + list(media_hosts))) if host else []
    if not hosts or any(not isinstance(h,str) or not re.fullmatch(r'[A-Za-z0-9.-]+',h) for h in hosts):
        raise PipelineError('Supply plain allowed hostnames')
    directory = Path(directory).resolve(); directory.mkdir(parents=True, exist_ok=True)
    for name in ('source-page.html', 'discovery.json'): managed(directory,name)
    if (directory/'acquisition.json').exists():
        raise PipelineError('Acquisition already exists; use a new directory for new discovery')
    raw, evidence = bounded_fetch(page_url, [host], PAGE_LIMIT)
    if 'html' not in evidence.get('content_type','').lower() and not raw.lstrip().lower().startswith((b'<!doctype html', b'<html')):
        raise PipelineError('Source did not return HTML')
    candidates = extract_media(raw.decode('utf-8','replace'), evidence['final_url'], hosts)
    report = {'schema_version': 1, 'requested_model': model.strip(), 'source_page_url': page_url,
              'allowed_media_hosts': hosts, 'page_evidence': evidence, 'page_snapshot': 'source-page.html',
              'candidates': candidates, 'official_identity_verified': False, 'publication_authorized': False,
              'limits': ['Direct static media only; no automatic official identity or semantic verification']}
    managed(directory,'source-page.html').write_bytes(raw)
    write_json(managed(directory,'discovery.json'), report)
    return report


def load_discovery(directory):
    report = read_json(managed(directory,'discovery.json'))
    if sha(managed(directory,'source-page.html')) != report['page_evidence']['sha256']:
        raise PipelineError('Source snapshot changed after discovery')
    return report


def acquire_official(directory, candidate_ids, max_bytes=MEDIA_LIMIT):
    if type(max_bytes) is not int or not 0 < max_bytes <= MEDIA_LIMIT:
        raise PipelineError('Media byte limit must be between 1 and 100000000')
    if not candidate_ids or len(candidate_ids) > 3 or len(set(candidate_ids)) != len(candidate_ids):
        raise PipelineError('Select one to three unique candidate IDs')
    directory = Path(directory).resolve(); discovery = load_discovery(directory)
    index = {c['id']: c for c in discovery['candidates']}
    if any(i not in index for i in candidate_ids): raise PipelineError('Unknown candidate ID')
    path = managed(directory,'acquisition.json')
    report = read_json(path) if path.exists() else {'schema_version': 1, 'downloads': [], 'publication_authorized': False}
    discovery_hash = sha(managed(directory,'discovery.json'))
    if report.get('discovery_sha256',discovery_hash) != discovery_hash:
        raise PipelineError('Discovery changed after acquisition')
    report['discovery_sha256'] = discovery_hash
    existing = {a['id']: a for a in report['downloads']}
    for ident in candidate_ids:
        candidate = index[ident]
        if ident in existing:
            item = existing[ident]
            local = managed(directory,item['file'])
            if sha(local) != item['sha256'] or item['download_url'] != candidate['download_url']:
                raise PipelineError('Existing media identity or bytes changed')
            continue
        filename = ident + Path(urlparse(candidate['download_url']).path).suffix.lower()
        target = managed(directory,filename)
        raw, evidence = bounded_fetch(candidate['download_url'], discovery['allowed_media_hosts'], max_bytes, timeout=90)
        if not (raw[:4] == b'\x1aE\xdf\xa3' or raw[4:8] == b'ftyp'):
            raise PipelineError('Downloaded bytes are not supported video')
        target.write_bytes(raw)
        media = probe(target); video = next((s for s in media['streams'] if s.get('codec_type') == 'video'),None)
        duration = float(media['format']['duration'])
        if not video or not math.isfinite(duration) or not 1 <= duration <= 1800 or not 160 <= video['width'] <= 7680 or not 90 <= video['height'] <= 4320:
            raise PipelineError('Media dimensions or duration outside bounds')
        item = {**candidate, 'file': filename, 'sha256': sha(target), 'fetch_evidence': evidence,
                'duration': duration, 'width': video['width'], 'height': video['height'],
                'source_page_url': discovery['source_page_url'], 'requested_model': discovery['requested_model']}
        report['downloads'].append(item)
        # Persist each success so a later failure cannot hide a completed download.
        write_json(path,report)
    return report


def review_official(directory, review_file):
    """Import explicit reviewer assertions; check their binding, not their truth."""
    directory = Path(directory).resolve(); discovery = load_discovery(directory)
    acquisition = read_json(managed(directory,'acquisition.json'))
    if acquisition['discovery_sha256'] != sha(managed(directory,'discovery.json')):
        raise PipelineError('Discovery changed after acquisition')
    records = read_json(review_file).get('reviews')
    if not isinstance(records,list) or not records: raise PipelineError('Nonempty reviews list required')
    index = {a['id']:a for a in acquisition['downloads']}; result = []; seen = set()
    for record in records:
        ident = record.get('candidate_id')
        if ident not in index or ident in seen: raise PipelineError('Unknown or duplicate reviewed candidate')
        seen.add(ident); item = index[ident]; path = managed(directory,item['file'])
        if sha(path) != item['sha256']: raise PipelineError('Media bytes changed after acquisition')
        proof = validate_model_provenance({'model_provenance':record.get('model_provenance')},discovery['requested_model'])
        if proof['primary_source_url'] != discovery['source_page_url']:
            raise PipelineError('Review is not bound to discovered primary page')
        if proof['asset_sha256'] != item['sha256'] or proof['source_video_sha256'] != item['sha256']:
            raise PipelineError('Review hashes must bind to the downloaded original video')
        if record.get('page_sha256') != discovery['page_evidence']['sha256']:
            raise PipelineError('Review does not bind to saved source page')
        ranges = record.get('reviewed_ranges')
        if not isinstance(ranges,list) or not ranges: raise PipelineError('Timestamped scene review required')
        for span in ranges:
            start,end = span.get('start'),span.get('end')
            if any(type(v) not in (int,float) or not math.isfinite(v) for v in (start,end)) or not 0 <= start < end <= item['duration']:
                raise PipelineError('Invalid reviewed source range')
            if not isinstance(span.get('description'),str) or not span['description'].strip():
                raise PipelineError('Each reviewed range needs a scene description')
        result.append({**item, 'path':str(path), 'model_provenance':proof, 'reviewed_ranges':ranges,
                       'source_identity_reviewed':True,'on_screen_result_reviewed':True,
                       'review_basis':'Imported human assertions; not automated semantic validation'})
    report = {'assets':result, 'acquisition_sha256':sha(managed(directory,'acquisition.json')),
              'review_input_sha256':sha(Path(review_file)), 'publication_authorized':False}
    write_json(managed(directory,'reviewed-assets.json'),report)
    return report
