"""Prepare reviewable, evidence-bound platform copy and GPT image handoffs.

This module never calls an image or publishing API. A host image-generation
step must create the cover and a local generation record before ``check``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

from PIL import Image

from . import post_delivery
from .download_support import digest, write_json

HERE = Path(__file__).resolve().parents[1]
DEFAULT_PROFILES = HERE / 'examples/platforms/profiles.json'
ID = re.compile(r'^[a-z0-9][a-z0-9_-]{0,63}$')
BRAND_RULES = {
    'identity': 'electric_lime',
    'palette': {'bright_green': '#d1fe17', 'deep_gray': '#101113', 'white': '#f1f2ed'},
    'style': 'Use the existing electric_lime palette with readable contrast, one visual focus, and minimal text.',
    'truthfulness': 'GPT-generated editorial artwork only; do not imitate screenshots, frames, interface states, or claim-specific real footage.',
    'copy': 'No invented first-person experience, test, outcome, or product efficacy. Make claims traceable to current film claim_ids and source_ids.'
}


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def sha_text(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


def safe_file(root, relative):
    if not isinstance(relative, str) or not relative:
        raise ValueError('Expected a project-relative file path')
    path = root / relative
    if path.is_symlink():
        raise ValueError('Packaging inputs may not be symlinks')
    path = path.resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError('Packaging file is missing or outside project')
    return path


def accepted(project):
    root = Path(project).resolve()
    handoff = post_delivery.reserve(root)
    packet = read(safe_file(root, handoff['handoff']))
    if packet.get('video_sha256') != handoff['video_sha256']:
        raise ValueError('Accepted film binding changed')
    brief = read(safe_file(root, 'brief.json'))
    evidence_data = read(safe_file(root, 'research/evidence.json'))
    rows = evidence_data.get('sources') if isinstance(evidence_data, dict) else None
    if not isinstance(rows, list):
        raise ValueError('Evidence must contain a sources list')
    evidence = {row['id']: row for row in rows if isinstance(row, dict) and isinstance(row.get('id'), str)}
    if len(evidence) != len(rows):
        raise ValueError('Evidence source IDs are missing or duplicated')
    claims = {}
    for i, beat in enumerate(brief.get('beats', []), 1):
        if not isinstance(beat, dict) or not isinstance(beat.get('text'), str):
            continue
        ids = beat.get('source_ids', [])
        if not isinstance(ids, list) or any(sid not in evidence for sid in ids):
            raise ValueError(f'Beat {i} refers to an unknown evidence source')
        claims[f'beat-{i:02d}'] = {'text': beat['text'], 'source_ids': sorted(set(ids))}
    if not claims:
        raise ValueError('Accepted brief has no source-bound claims')
    sources = {sid: {'url': row.get('url'), 'title': row.get('title', row.get('author', sid))}
               for sid, row in evidence.items() if row.get('url')}
    return root, packet, brief, claims, sources


def _profile_data(path=None):
    source = Path(path or DEFAULT_PROFILES).resolve()
    data = read(source)
    if data.get('schema') != 'platform-profiles/v1' or not isinstance(data.get('platforms'), dict):
        raise ValueError('Unsupported platform profiles')
    brand = data.get('brand', {})
    if brand.get('name') != BRAND_RULES['identity'] or brand.get('palette') != BRAND_RULES['palette']:
        raise ValueError('Platform profile brand must match the existing electric_lime palette')
    return source, data


def load_profiles(path=None):
    return _profile_data(path)[1]['platforms']


def _generation_requests(profile):
    return [{'ratio': ratio, 'reuse_group': f'aspect-{ratio.replace(":", "x")}',
             'recommended_px': spec['recommended'], 'minimum_px': spec['minimum'],
             'prompt_rules': [BRAND_RULES['style'], BRAND_RULES['truthfulness'],
                              'Adapt composition to this platform crop; keep all key content inside the safe area.',
                              'Use no more than a few short words; avoid tiny text and fabricated interface elements.']}
            for ratio, spec in profile['cover_variants'].items()]


def plan(project, platforms=None, profiles_path=None):
    root, handoff, brief, claims, sources = accepted(project)
    profile_source, profile_data = _profile_data(profiles_path)
    profiles = profile_data['platforms']
    profile_sha = digest(profile_source)
    chosen = list(profiles) if platforms is None else list(platforms)
    if not chosen or len(set(chosen)) != len(chosen) or any(p not in profiles for p in chosen):
        raise ValueError('Unknown or duplicate target platform')
    requested_platforms = list(chosen)
    relative = 'packaging/draft.json'
    path = root / relative
    record_path = root / 'packaging/plan-record.json'
    plan_record = {'schema': 'platform-packaging-plan/v1', 'video_sha256': handoff['video_sha256'],
                   'source_hashes': handoff['inputs'], 'profile_sha256': profile_sha,
                   'requested_platforms': requested_platforms}
    if record_path.exists():
        old_record = read(safe_file(root, 'packaging/plan-record.json'))
        if old_record.get('profile_sha256') != profile_sha:
            raise ValueError('Existing platform plan is stale after profile change; preserve it and create a new project version')
        if old_record != plan_record:
            raise ValueError('Existing platform plan record differs; preserve it and create a new project version')
    elif path.exists():
        raise ValueError('Existing draft has no immutable plan record; preserve it and inspect')
    else:
        record_path.parent.mkdir(parents=True, exist_ok=True)
        write_json(record_path, plan_record)
    plan_record_sha = digest(record_path)
    if path.exists():
        old = read(path)
        if old.get('video_sha256') != handoff['video_sha256'] or old.get('source_hashes') != handoff['inputs']:
            raise ValueError('Existing draft is stale; preserve it and create a new version')
        if old.get('profile_binding', {}).get('source_sha256') != profile_sha:
            raise ValueError('Existing draft is stale after platform profile change; preserve it and create a new version')
        if (old.get('requested_platforms') != requested_platforms or
                old.get('plan_record_sha256') != plan_record_sha):
            raise ValueError('Existing draft differs from its immutable plan record')
        return {'draft': relative, 'draft_sha256': digest(path), 'existing': True}
    platform_rows = {}
    for name in chosen:
        profile = profiles[name]
        platform_rows[name] = {'profile': profile, 'title_candidates': [], 'recommended_title': None,
                               'description': None, 'claim_ids': [], 'source_ids': [],
                               'source_links': [], 'covers': [],
                               'editorial_rules': profile.get('editorial_strategy', {}),
                               'generation_requests': _generation_requests(profile)}
    profile_binding = {'source_sha256': profile_sha, 'source': 'repository_default' if profiles_path is None else 'custom_snapshot'}
    if profiles_path is not None:
        snapshot_path = root / 'packaging/profile-snapshot.json'
        snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        if snapshot_path.exists():
            if read(snapshot_path) != profile_data:
                raise ValueError('Existing platform profile snapshot differs; preserve it and inspect')
        else:
            write_json(snapshot_path, profile_data)
        profile_binding.update(snapshot_path='packaging/profile-snapshot.json',
                               snapshot_sha256=digest(snapshot_path))
    draft = {'schema': 'platform-packaging-draft/v1', 'video_sha256': handoff['video_sha256'],
             'source_hashes': handoff['inputs'], 'profile_binding': profile_binding,
             'profile_catalog': profiles, 'requested_platforms': requested_platforms,
             'plan_record_sha256': plan_record_sha,
             'profile_catalog_sha256': sha_text(profiles), 'brand_rules': BRAND_RULES,
             'claims': claims, 'sources': sources,
             'platforms': platform_rows, 'review_status': 'draft'}
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, draft)
    return {'draft': relative, 'draft_sha256': digest(path), 'existing': False}


def _check_copy(value, limit, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{label} is required')
    if len(value) > limit:
        raise ValueError(f'{label} exceeds project editorial budget ({limit})')


def check(project, profiles_path=None):
    root = Path(project).resolve()
    rel = 'packaging/draft.json'
    draft_path = safe_file(root, rel)
    draft = read(draft_path)
    handoff = read(safe_file(root, f'post-delivery/{draft["video_sha256"]}/handoff.json'))
    if draft.get('schema') != 'platform-packaging-draft/v1' or draft.get('video_sha256') != handoff.get('video_sha256'):
        raise ValueError('Draft is not bound to the accepted current film')
    if draft.get('brand_rules') != BRAND_RULES:
        raise ValueError('Draft must preserve the approved cross-platform brand/truthfulness rules')
    # Re-run the real reserve gates and source binding; a complete flag alone is insufficient.
    _, current, _, claims, sources = accepted(root)
    if current['video_sha256'] != draft['video_sha256'] or current['inputs'] != draft.get('source_hashes'):
        raise ValueError('Film or editorial inputs changed after planning')
    if draft.get('claims') != claims or draft.get('sources') != sources:
        raise ValueError('Claim/source register changed after planning')
    plan_record_path = safe_file(root, 'packaging/plan-record.json')
    if draft.get('plan_record_sha256') != digest(plan_record_path):
        raise ValueError('Draft differs from its immutable plan record')
    plan_record = read(plan_record_path)
    requested = draft.get('requested_platforms')
    if (plan_record.get('schema') != 'platform-packaging-plan/v1' or
            plan_record.get('video_sha256') != draft['video_sha256'] or
            plan_record.get('source_hashes') != draft.get('source_hashes') or
            plan_record.get('requested_platforms') != requested):
        raise ValueError('Draft differs from its immutable plan record')
    binding = draft.get('profile_binding', {})
    expected_source = Path(profiles_path).resolve() if profiles_path else DEFAULT_PROFILES
    if not expected_source.is_file() or digest(expected_source) != binding.get('source_sha256'):
        if profiles_path or binding.get('source') == 'repository_default':
            raise ValueError('Platform profile configuration is stale; re-plan with the current file')
        snapshot_path = safe_file(root, binding.get('snapshot_path'))
        if digest(snapshot_path) != binding.get('snapshot_sha256'):
            raise ValueError('Platform profile snapshot hash mismatch')
        snapshot = read(snapshot_path)
        if snapshot.get('schema') != 'platform-profiles/v1' or snapshot.get('brand', {}).get('palette') != BRAND_RULES['palette']:
            raise ValueError('Platform profile snapshot is invalid')
        live_data = snapshot
    else:
        live_data = read(expected_source)
    profiles = live_data.get('platforms')
    if not isinstance(profiles, dict) or draft.get('profile_catalog_sha256') != sha_text(profiles):
        raise ValueError('Platform profile catalog is stale')
    if draft.get('profile_catalog') != profiles:
        raise ValueError('Platform profile catalog is stale')
    if (not isinstance(requested, list) or not requested or len(set(requested)) != len(requested) or
            any(platform not in profiles for platform in requested) or set(requested) != set(draft.get('platforms', {}))):
        raise ValueError('Draft planned platform set differs from its immutable plan record')
    if plan_record.get('profile_sha256') != binding.get('source_sha256'):
        raise ValueError('Platform plan record profile hash differs from draft')
    for platform, row in draft.get('platforms', {}).items():
        if platform not in profiles or row.get('profile') != profiles[platform]:
            raise ValueError(f'Unknown or stale profile: {platform}')
        profile = row['profile']; titles = row.get('title_candidates')
        if (row.get('editorial_rules') != profile.get('editorial_strategy', {}) or
                row.get('generation_requests') != _generation_requests(profile)):
            raise ValueError(f'{platform}: editorial or cover-generation rules changed after plan')
        if not isinstance(titles, list) or len(titles) != 3 or row.get('recommended_title') not in titles:
            raise ValueError(f'{platform}: provide exactly 3 titles and select one')
        for title in titles:
            _check_copy(title, profile['editorial_title_budget'], f'{platform} title')
        _check_copy(row.get('description'), profile['editorial_description_budget'], f'{platform} description')
        claim_ids = row.get('claim_ids'); source_ids = row.get('source_ids')
        if not claim_ids or any(cid not in claims for cid in claim_ids):
            raise ValueError(f'{platform}: copy needs valid claim_ids from this film')
        allowed_sources = set(sid for cid in claim_ids for sid in claims[cid]['source_ids'])
        if not source_ids or not set(source_ids) <= allowed_sources:
            raise ValueError(f'{platform}: unsupported source_ids')
        links = row.get('source_links')
        if not isinstance(links, list) or not links or any(
                not isinstance(link, dict) or link.get('source_id') not in source_ids or
                link.get('url') != sources.get(link.get('source_id'), {}).get('url') for link in links):
            raise ValueError(f'{platform}: provide explicit links to supporting sources')
        if {link['source_id'] for link in links} != set(source_ids):
            raise ValueError(f'{platform}: link every supporting source')
        covers = row.get('covers')
        if not isinstance(covers, list) or not covers:
            raise ValueError(f'{platform}: cover variants are required')
        seen_ratios = set()
        for cover in covers:
            ratio = cover.get('ratio'); expected = profile['cover_variants'].get(ratio)
            if not expected or ratio in seen_ratios: raise ValueError(f'{platform}: invalid/duplicate cover ratio')
            seen_ratios.add(ratio)
            image_path = safe_file(root, cover.get('path'))
            if image_path.suffix.lower() not in ('.png', '.jpg', '.jpeg'):
                raise ValueError('Cover must be PNG or JPG')
            max_bytes = profile.get('max_file_bytes')
            if max_bytes is not None and image_path.stat().st_size > max_bytes:
                raise ValueError('Cover exceeds configured platform upload byte limit')
            if cover.get('sha256') != digest(image_path): raise ValueError('Cover image hash mismatch')
            with Image.open(image_path) as image:
                image.verify()
            with Image.open(image_path) as image:
                width, height = image.size
            min_width, min_height = expected['minimum']
            aspect = tuple(map(int, ratio.split(':')))
            if (width < min_width or height < min_height or
                    abs(width / height - aspect[0] / aspect[1]) > .002):
                raise ValueError('Cover dimensions violate configured ratio/minimum')
            generation = cover.get('generation')
            if not isinstance(generation, dict) or generation.get('provider') != 'builtin_imagegen':
                raise ValueError('Cover must identify builtin_imagegen as its provider')
            record = safe_file(root, generation.get('record_path'))
            if generation.get('record_sha256') != digest(record): raise ValueError('Image generation record hash mismatch')
            record_data = read(record)
            if record_data.get('provider') != 'builtin_imagegen' or record_data.get('output_sha256') != cover['sha256']:
                raise ValueError('Generation record does not bind this generated image')
        if seen_ratios != set(profile['cover_variants']):
            raise ValueError(f'{platform}: generate every configured cover variant')
    return {'valid': True, 'draft': rel, 'draft_sha256': digest(draft_path),
            'platforms': list(draft['platforms'])}


def _json_bytes(value):
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode('utf-8')


def _expected_package_files(draft, checked, review_path):
    image_hashes = sorted(c['sha256'] for row in draft['platforms'].values() for c in row['covers'])
    manifest = {'schema': 'platform-packages/v1', 'video_sha256': draft['video_sha256'],
                'draft_sha256': checked['draft_sha256'], 'review_sha256': digest(review_path),
                'profile_sha256': draft['profile_binding']['source_sha256'],
                'status': 'reviewed_ready_for_user', 'published': False, 'platforms': {}}
    files = {}
    for platform, row in draft['platforms'].items():
        package = {k: row[k] for k in ('title_candidates', 'recommended_title', 'description',
                                       'source_links', 'covers', 'claim_ids', 'source_ids',
                                       'editorial_rules', 'generation_requests')}
        manifest['platforms'][platform] = package
        files[f'{platform}.txt'] = (
            f'Title: {row["recommended_title"]}\n\nDescription:\n{row["description"]}\n'.encode('utf-8'))
        files[f'{platform}.json'] = _json_bytes(package)
    files['manifest.json'] = _json_bytes(manifest)
    return files


def _verify_existing_package(root, output, expected):
    if output.is_symlink() or not output.is_dir() or not output.resolve().is_relative_to(root):
        raise ValueError('Existing final package is outside project or is not a directory')
    actual_names = {p.name for p in output.iterdir()}
    if actual_names != set(expected):
        raise ValueError('An incomplete or unexpected existing final package needs repair; it was not overwritten')
    for name, expected_bytes in expected.items():
        path = output / name
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(output.resolve()):
            raise ValueError('An incomplete or unsafe existing final package needs repair; it was not overwritten')
        if path.read_bytes() != expected_bytes:
            raise ValueError('An existing final package differs from current reviewed inputs; it was not overwritten')


def finalize(project, profiles_path=None):
    root = Path(project).resolve(); checked = check(root, profiles_path)
    draft_path = root / checked['draft']; draft = read(draft_path)
    review_path = safe_file(root, 'packaging/review.json'); review = read(review_path)
    image_hashes = sorted(c['sha256'] for row in draft['platforms'].values() for c in row['covers'])
    if (review.get('verdict') != 'pass' or review.get('draft_sha256') != checked['draft_sha256'] or
            sorted(review.get('image_hashes', [])) != image_hashes):
        raise ValueError('Packaging review must pass and bind current draft and cover hashes')
    output = root / f'post-delivery/{draft["video_sha256"]}/packaging/final'
    if not output.parent.resolve().is_relative_to(root):
        raise ValueError('Final package directory escapes project')
    expected = _expected_package_files(draft, checked, review_path)
    if output.is_symlink():
        raise ValueError('Existing final package is a symlink; it was not overwritten')
    if output.exists():
        _verify_existing_package(root, output, expected)
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        if not output.parent.resolve().is_relative_to(root):
            raise ValueError('Final package directory escapes project')
        temporary = Path(tempfile.mkdtemp(prefix='.platform-final-', dir=output.parent))
        try:
            for name, contents in expected.items():
                (temporary / name).write_bytes(contents)
            try:
                os.rename(temporary, output)
                temporary = None
            except OSError:
                if output.exists():
                    _verify_existing_package(root, output, expected)
                else:
                    raise
        finally:
            if temporary is not None and temporary.exists():
                shutil.rmtree(temporary)
    return {'manifest': str((output / 'manifest.json').relative_to(root)),
            'status': 'reviewed_ready_for_user', 'published': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('action', choices=['plan','check','finalize'])
    parser.add_argument('project'); parser.add_argument('--platform', action='append'); parser.add_argument('--profiles')
    args = parser.parse_args(argv)
    result = plan(args.project, args.platform, args.profiles) if args.action == 'plan' else check(args.project, args.profiles) if args.action == 'check' else finalize(args.project, args.profiles)
    print(json.dumps(result, ensure_ascii=False, indent=2)); return 0


if __name__ == '__main__': raise SystemExit(main())
