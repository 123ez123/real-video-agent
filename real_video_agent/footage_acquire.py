"""Commons search output -> bounded real downloads -> motion ranges for review.

License labels are discovery metadata, not a legal clearance. Nothing here
publishes media or treats the downloaded pictures as the original AI result.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import re
from pathlib import Path
from urllib.parse import urlparse, unquote
import numpy as np
from .core import ROOT, PipelineError, fetch, probe, run, write_json, clean_text, sha

ACCEPTED_LABELS = {'CC0', 'CC0 1.0', 'CC BY 3.0', 'CC BY 4.0', 'CC BY-SA 3.0', 'CC BY-SA 4.0', 'GPLv3'}
PREFERRED = {'clock': ['mechanical', 'movement', 'pendulum'],
             'blender': ['modeling', 'introduction', 'fundamentals'],
             'shooter': ['xonotic', 'red eclipse', 'openarena', 'gameplay'],
             'racing': ['torcs', 'supertuxkart', 'benchmark', 'gameplay']}
RELEVANT_TITLE = {'clock': r'\bclock\b|horloge|pendulum|uhr',
                  'blender': r'\bblender\b',
                  'shooter': r'xonotic|red eclipse|openarena|freedoom|first.person.shooter',
                  'racing': r'supertux\s*kart|\btorcs\b|\bracing\b'}


def candidate_policy(candidate, max_bytes=50_000_000):
    """Return reasons for exclusion from an attributed local review download."""
    reasons = []
    url = urlparse(candidate.get('download_url', ''))
    source = urlparse(candidate.get('source_url', ''))
    try:ports_ok=url.port in (None,443) and source.port in (None,443)
    except ValueError:ports_ok=False
    if url.scheme != 'https' or url.hostname != 'upload.wikimedia.org' or url.username or url.password or not ports_ok:
        reasons.append('not an HTTPS Commons media URL')
    if source.scheme != 'https' or source.hostname != 'commons.wikimedia.org' or source.username or source.password or not ports_ok:
        reasons.append('missing Commons source binding')
    if candidate.get('license') not in ACCEPTED_LABELS or not candidate.get('license_url'):
        reasons.append('missing/unsupported reuse metadata')
    if not candidate.get('artist_html'):
        reasons.append('missing creator metadata')
    size = candidate.get('size')
    if type(size) is not int or not 0 < size <= max_bytes:
        reasons.append('download size outside bounds')
    return reasons


def rank_candidates(searches, concept):
    by_id = {}
    for search in searches:
        if search['concept'] != concept:
            continue
        for item in search['results']:
            text = (item.get('title', '') + ' ' + clean_text(item.get('description_html', ''))).lower()
            # Search engines can return approximate or unrelated results. Never
            # promote a zero-evidence result just because the query mentioned it.
            if not re.search(RELEVANT_TITLE[concept], item.get('title',''), re.I):
                continue
            score = sum(10 for w in PREFERRED.get(concept, []) if w in text)
            # Prefer the specific requested operation, not broad software intro.
            if 'modeling introduction' in text: score += 20
            if 'mechanical movement' in text: score += 20
            if 'xonotic' in text: score += 20
            if 'benchmark' in text and concept == 'racing': score += 10
            value = {**item, 'metadata_score': score, 'concept': concept}
            identity = item.get('pageid', item['download_url'])
            if identity not in by_id or by_id[identity]['metadata_score'] < score:
                by_id[identity] = value
    ranked=sorted(by_id.values(), key=lambda x: (-x['metadata_score'], x.get('size') or 10**12))
    result=[];seen=set()
    for candidate in ranked:
        identity=urlparse(candidate['download_url'])._replace(query='',fragment='').geturl()
        if identity not in seen:result.append(candidate);seen.add(identity)
    return result


def motion_range(path, duration, max_span=30):
    """Low-resolution frame differences select motion, not semantic truth."""
    import subprocess
    if not math.isfinite(float(duration)) or float(duration)<=0 or not math.isfinite(float(max_span)) or max_span<=0:
        raise PipelineError('Invalid motion-analysis duration')
    span = min(float(duration), 180.0)
    p = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-t', str(span), '-vf',
                        'fps=2,scale=160:90,format=gray', '-f', 'rawvideo', 'pipe:1'], capture_output=True, timeout=120)
    if p.returncode:
        raise PipelineError('Cannot decode candidate motion samples')
    count = len(p.stdout) // (160*90)
    if len(p.stdout)%(160*90) or count/2+.5 < span:
        raise PipelineError('Incomplete motion sample decode; source range cannot be trusted')
    if count < 4:
        raise PipelineError('Too few decodable motion samples')
    frames = np.frombuffer(p.stdout[:count*160*90], dtype=np.uint8).reshape(count, 90, 160)
    changes = np.abs(frames[1:].astype(np.float32)-frames[:-1].astype(np.float32)).mean(axis=(1, 2))
    length = min(max_span, span-1)
    if length < 2:
        raise PipelineError('Candidate too short')
    samples = max(2, min(len(changes), round(length*2)))
    scores = np.convolve(np.minimum(changes, 40), np.ones(samples)/samples, mode='valid')
    start = min(float(np.argmax(scores))/2, span-length)
    strength = float(max(scores))
    if strength < .3:
        raise PipelineError('Candidate appears static; motion threshold not reached')
    return {'start': round(start, 3), 'end': round(start+length, 3),
            'motion_score': round(strength, 4), 'method': 'pixel frame difference; not semantic matching'}


def acquire(search_file, directory, per_concept=1, max_bytes=50_000_000, known_assets=None):
    if per_concept not in (1, 2) or not 0 < max_bytes <= 50_000_000:
        raise PipelineError('Invalid download bounds')
    data = json.loads(Path(search_file).read_text())
    key=lambda u:unquote(u).replace(' ','_')
    known={key(a['source_page']):a for a in json.loads(Path(known_assets).read_text())['assets']} if known_assets else {}
    directory = Path(directory).resolve(); directory.mkdir(parents=True, exist_ok=True)
    def safe_output(path):
        if path.is_symlink() or not path.resolve().is_relative_to(directory):
            raise PipelineError('Unsafe symlink or path outside acquisition directory')
        return path
    safe_output(directory/'acquisition.json');safe_output(directory/'acquisition.json.tmp')
    report = {'downloaded': [], 'rejected': [], 'errors': [], 'unfilled_concepts': [],
              'publication_authorized': False, 'visual_review_required': True,
              'search_sha256': hashlib.sha256(Path(search_file).read_bytes()).hexdigest()}
    for concept in dict.fromkeys(q['concept'] for q in data['query_plan']):
        found = 0
        for candidate in rank_candidates(data['searches'], concept):
            cached=known.get(key(candidate.get('source_url','')))
            policy_candidate={**candidate,'size':min(candidate.get('size') or 0,max_bytes)} if cached else candidate
            reasons = candidate_policy(policy_candidate, max_bytes)
            if reasons:
                report['rejected'].append({'title': candidate['title'], 'concept': concept, 'reasons': reasons}); continue
            try:
                identity = hashlib.sha256(candidate['download_url'].encode()).hexdigest()[:20]
                path = directory / (identity + Path(urlparse(candidate['download_url']).path).suffix.lower())
                evidence_path = path.with_suffix('.fetch.json')
                sheet = directory / (identity + '-contact.jpg')
                for managed in (path,evidence_path,evidence_path.with_suffix('.json.tmp'),sheet):safe_output(managed)
                if cached:
                    if cached.get('download_url') != candidate['download_url']:
                        raise PipelineError('Curated cache download URL mismatch')
                    relative=cached['local_source']
                    if relative.startswith(ROOT.name+'/'):relative=relative[len(ROOT.name)+1:]
                    path=(ROOT/relative).resolve()
                    if not path.is_relative_to(ROOT) or not path.is_file() or sha(path)!=cached['sha256']:
                        raise PipelineError('Curated cache path or checksum invalid')
                    evidence={'mode':'verified-existing-download','sha256':cached['sha256'],'bytes':path.stat().st_size,
                              'url':cached['download_url'],'source_url':cached['source_page']}
                elif path.exists() and evidence_path.exists():
                    evidence = json.loads(evidence_path.read_text())
                    if evidence.get('url')!=candidate['download_url']:
                        raise PipelineError('Cached download evidence URL mismatch')
                    if hashlib.sha256(path.read_bytes()).hexdigest() != evidence['sha256']:
                        raise PipelineError('Cached download checksum mismatch')
                else:
                    raw, evidence = fetch(candidate['download_url'], max_bytes=max_bytes, timeout=60)
                    if not (raw[:4] == b'\x1aE\xdf\xa3' or raw[4:8] == b'ftyp' or raw[:4] == b'OggS'):
                        raise PipelineError('Downloaded bytes are not supported video')
                    path.write_bytes(raw); write_json(evidence_path, evidence)
                info = probe(path); video = next((s for s in info['streams'] if s.get('codec_type') == 'video'), None)
                dur = float(info['format']['duration'])
                if not video or video['width'] < 320 or video['height'] < 180 or not 3 <= dur <= 900:
                    raise PipelineError('Video dimensions/duration outside bounds')
                selected = motion_range(path, dur)
                step = max(.25, (selected['end']-selected['start'])/6)
                run(['ffmpeg', '-v', 'error', '-y', '-ss', str(selected['start']), '-i', path,
                     '-vf', f'fps=1/{step},scale=320:-1,tile=3x2', '-frames:v', '1', sheet])
                report['downloaded'].append({**candidate, 'local_file': str(path), 'fetch_evidence': evidence,
                    'duration': dur, 'width': video['width'], 'height': video['height'], 'motion_range': selected,
                    'contact_sheet': str(sheet), 'visual_reviewed': False, 'rights_cleared_for_publication': False,
                    'review_notice': 'Source metadata may be wrong or incomplete. Check actual pictures, source, authorship and license before use.'})
                found += 1
                if found >= per_concept: break
            except Exception as exc:
                report['errors'].append({'title': candidate['title'], 'concept': concept, 'error': str(exc)})
        if found < per_concept: report['unfilled_concepts'].append(concept)
    write_json(directory/'acquisition.json', report)
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__); p.add_argument('search_file'); p.add_argument('directory')
    p.add_argument('--per-concept', type=int, default=1); p.add_argument('--known-assets'); a = p.parse_args()
    r = acquire(a.search_file, a.directory, per_concept=a.per_concept,known_assets=a.known_assets)
    print(json.dumps({'downloaded': len(r['downloaded']), 'unfilled_concepts': r['unfilled_concepts'], 'errors': r['errors']}, ensure_ascii=False))
