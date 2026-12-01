"""Pre-voice scope and progression check for single-topic editorial scripts."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def fingerprint(document, evidence):
    # The existing narrative signoff is issued after this review.
    script = {k: v for k, v in document.items() if k not in ('story_signoff', 'narrative_review')}
    data = json.dumps([script, evidence], ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def words(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'Story review needs {field}')
    return value.strip()


def scope(record):
    kind = record.get('kind')
    subjects = record.get('subjects')
    if kind not in ('observation', 'preference_vote', 'matched_test', 'training_pair',
                    'cost', 'reported_limit', 'causal_test'):
        raise ValueError('Unknown evidence or claim kind')
    if not isinstance(subjects, list) or not subjects:
        raise ValueError('Specify exactly which products, versions or stages were compared')
    ids = {words(s, 'subject') for s in subjects}
    if len(ids) != len(subjects) or (kind in ('preference_vote', 'matched_test', 'training_pair') and len(ids)<2):
        raise ValueError('Comparison needs distinct subjects')
    return kind, ids


def validate(document, evidence, rows, *, check_signoff=True):
    outline = document.get('story_outline') or {}
    if not isinstance(outline, dict):
        raise ValueError('Story outline must be an object')
    words(outline.get('question'), 'one viewer question before narration')
    sections = outline.get('sections')
    if not isinstance(sections, list) or not sections:
        raise ValueError('Story outline must cover the opening through the conclusion')
    catalog = outline.get('observations') or {}
    if not isinstance(catalog, dict):
        raise ValueError('Invalid observation index')
    cursor = 0
    findings = set()
    prior_subjects = set()
    prior_kind = None
    for n, section in enumerate(sections, 1):
        if not isinstance(section, dict):
            raise ValueError(f'Section {n} must be an object')
        end = section.get('end')
        if type(end) is not int or not cursor < end <= len(rows):
            raise ValueError(f'Section {n}: invalid exclusive end index')
        window = rows[cursor:end]
        spoken = ' '.join(r[0] for r in window)
        quote = words(section.get('quote'), 'actual narrated claim')
        if quote not in spoken:
            raise ValueError(f'Section {n}: reviewed claim missing from current narration')
        finding = words(section.get('adds'), 'new information for the main question')
        if finding in findings:
            raise ValueError(f'Section {n}: repeated finding; condense or replace the section')
        findings.add(finding)
        if n > 1:
            words(section.get('why_next'), 'why the preceding answer leads here')
        sources = {sid for line, ids in window if quote in line for sid in ids}
        if n > 1:
            relation = section.get('relation')
            if relation not in ('next_test', 'qualification', 'explanation', 'conclusion'):
                raise ValueError(f'Section {n}: declare how this passage advances the story')
            kind, subjects = scope(section)
            # Catch the observed false bridge even if the writer labels it a qualification.
            asserts_vote_reason = prior_kind == 'preference_vote' and re.search(
                r'(?:要弄明白|要解释|这就解释了|这说明了)(?:[^。！？]{0,24})(?:更喜欢|为何获选|为什么胜出|盲投胜因)', spoken)
            if (relation == 'explanation' or asserts_vote_reason) and (kind != 'causal_test' or subjects != prior_subjects):
                raise ValueError(f'Section {n}: explaining the previous outcome requires causal evidence on the same subjects')
        observation_id = words(section.get('observation'), 'observation ID')
        obs = catalog.get(observation_id)
        if not isinstance(obs, dict) or obs.get('source') not in sources or obs['source'] not in evidence:
            raise ValueError(f'Section {n}: observation must come from a source bound to this passage')
        words(obs.get('locator'), 'original table, test or clip locator')
        if scope(section) != scope(obs):
            raise ValueError(f'Section {n}: claim and evidence compare different things; narrow the claim or replace the evidence')
        prior_kind, prior_subjects = scope(obs)
        cursor = end
    if cursor != len(rows):
        raise ValueError('Story outline leaves trailing material unreviewed')
    narrated = [r for r in rows if r[0].strip()]
    if not narrated:
        raise ValueError('Missing narration for editorial review')
    for row, key in [(narrated[0], 'opening'), (narrated[-1], 'answer')]:
        if words(outline.get(key), key) not in row[0]:
            raise ValueError(f'Story {key} must quote the actual opening or closing narration')
    digest = fingerprint(document, evidence)
    if check_signoff:
        signed = document.get('story_signoff') or {}
        if not isinstance(signed, dict) or signed.get('verdict') != 'pass' or signed.get('sha256') != digest:
            raise ValueError('Story review missing, rejected or stale; revise before narration')
        words(signed.get('editor_note'), 'editor decision on whether the ending answers the opening')
    return digest


def check_brief(config, brief, evidence):
    if config.get('program_format') == 'multi_item_briefing':
        return
    if config.get('require_story_review') or 'story_outline' in brief:
        return validate(brief, evidence, [(b['text'], b['source_ids']) for b in brief['beats']])


def feature_inputs(plan):
    shots = plan['shots']
    return ({s['evidence_url']: s['evidence_url'] for s in shots},
            [(s.get('text') or '', [s['evidence_url']]) for s in shots])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['fingerprint','check'])
    parser.add_argument('project', type=Path)
    args = parser.parse_args()
    root = args.project
    def read(name):
        return json.loads((root/name).read_text(encoding='utf-8-sig'))
    if (root/'feature.json').is_file():
        document = read('feature.json')
        evidence, rows = feature_inputs(document)
    else:
        document = read('brief.json')
        evidence = read('research/evidence.json')
        if isinstance(evidence.get('sources'), list):
            evidence = {s['id']:s for s in evidence['sources']}
        rows = [(b['text'],b['source_ids']) for b in document['beats']]
    print(validate(document, evidence, rows, check_signoff=args.action=='check'))


if __name__ == '__main__':
    main()
