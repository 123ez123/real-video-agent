"""Observable editorial handoffs, not automatic taste or listening judgments."""
import hashlib
import json
import math
from pathlib import Path
import wave

from .download_support import digest


RELATIONS = {'progression', 'contrast', 'parallel', 'cause', 'return'}
AUDIO_ASPECTS = {'intelligibility', 'continuity', 'delivery', 'pacing'}
AUDIO_INPUTS = ('script.json', 'voice/timing.json', 'voice/narration.wav')


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'Editorial {label} needs nonempty text')


def continuity_check(brief, *, required=False, require_review=True):
    """Bind every declared topic boundary to spoken beats and host observations."""
    if type(required) is not bool:
        raise ValueError('Continuity requirement must be boolean')
    plan = brief.get('narrative_plan', {})
    outline = plan.get('continuity') if isinstance(plan, dict) else None
    if outline is None and not required:
        return {'enabled': False}
    if not isinstance(outline, dict):
        raise ValueError('Narrative continuity outline is required before voice')
    _text(outline.get('throughline'), 'throughline')
    beats = brief.get('beats', [])
    sections = outline.get('sections')
    if not isinstance(sections, list) or not sections:
        raise ValueError('Continuity needs ordered sections')
    cursor, ids = 0, []
    for section in sections:
        if not isinstance(section, dict):
            raise ValueError('Continuity section must be an object')
        sid = section.get('id')
        _text(sid, 'section id')
        if sid in ids:
            raise ValueError('Continuity section ids must be unique')
        ids.append(sid)
        for key in ('question', 'contribution'):
            _text(section.get(key), key)
        indices = section.get('beat_indices')
        if (not isinstance(indices, list) or not indices
                or any(type(i) is not int for i in indices)
                or indices != list(range(cursor, cursor + len(indices)))
                or cursor + len(indices) > len(beats)):
            raise ValueError('Continuity sections must cover beats once in order')
        cursor += len(indices)
    if cursor != len(beats):
        raise ValueError('Continuity sections must cover all beats')
    # A chapter cannot disappear into one giant section to evade boundary review.
    owner = {i: s['id'] for s in sections for i in s['beat_indices']}
    for i in range(1, len(beats)):
        if (beats[i].get('chapter_id') != beats[i-1].get('chapter_id')
                and owner[i] == owner[i-1]):
            raise ValueError('Chapter boundary needs its own continuity section')
    transitions = outline.get('transitions')
    if not isinstance(transitions, list) or len(transitions) != len(sections)-1:
        raise ValueError('Continuity must cover every adjacent section boundary')
    excerpts = []
    for i, transition in enumerate(transitions):
        if not isinstance(transition, dict):
            raise ValueError('Continuity transition must be an object')
        left, right = sections[i:i+2]
        if (transition.get('from_section'), transition.get('to_section')) != (left['id'], right['id']):
            raise ValueError('Continuity transitions must follow adjacent sections')
        if not isinstance(transition.get('relation'), str) or transition['relation'] not in RELATIONS:
            raise ValueError('Continuity relation must be progression, contrast, parallel, cause or return')
        for key in ('handoff', 'reason_to_continue'):
            _text(transition.get(key), key)
        boundary = [left['beat_indices'][-1], right['beat_indices'][0]]
        if transition.get('boundary_beats') != boundary or any(type(x) is not int for x in transition['boundary_beats']):
            raise ValueError('Continuity boundary must bind the actual adjacent spoken beats')
        excerpt = []
        for index in boundary:
            _text(beats[index].get('text'), 'boundary narration')
            excerpt.append(beats[index]['text'])
        excerpts.append({'from_section': left['id'], 'to_section': right['id'],
                         'boundary_beats': boundary, 'spoken_excerpt': excerpt})
    if require_review:
        checks = brief.get('narrative_review', {}).get('continuity_checks')
        if not isinstance(checks, list) or len(checks) != len(excerpts):
            raise ValueError('Continuity review must examine every spoken boundary')
        for check, expected in zip(checks, excerpts):
            if not isinstance(check, dict) or any(check.get(k) != v for k, v in expected.items()):
                raise ValueError('Continuity review excerpt or boundary is stale')
            _text(check.get('observation'), 'continuity observation')
            if check.get('verdict') != 'pass':
                raise ValueError('Continuity boundary requests revision')
    return {'enabled': True, 'boundaries': excerpts, 'host_review_current': require_review,
            'semantic_quality_verified_by_program': False}


def audio_packet(root):
    root = Path(root)
    hashes = {name: digest(root/name) for name in AUDIO_INPUTS}
    timing = json.loads((root/'voice/timing.json').read_text(encoding='utf-8-sig'))
    if timing.get('sha256') != hashes['voice/narration.wav']:
        raise ValueError('Audio timing does not match narration bytes')
    try:
        with wave.open(str(root/'voice/narration.wav'), 'rb') as audio:
            seconds = audio.getnframes()/audio.getframerate()
    except (wave.Error, EOFError) as exc:
        raise ValueError('Audio review needs a valid WAV narration') from exc
    if not seconds or not math.isfinite(seconds):
        raise ValueError('Audio review needs nonempty narration')
    fingerprint = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    return {'sha256': fingerprint, 'inputs': hashes, 'audio_seconds': seconds,
            'scope': 'assembled_narration_only', 'time_origin': 'narration.wav starts at 0; timing clause times include start_offset',
            'contract': 'Listen to the complete narration without video. Review intelligibility, every topic join, '
                        'delivery and pacing, with timestamped observations. Silence reserved for titles/originals '
                        'is not evidence of reviewed source audio. Pass needs real full listening; transcripts, '
                        'ASR and loudness are insufficient. If listening is unavailable keep this job pending. '
                        'Return review with sha256, verdict pass/revise, reviewer, listening_verified, '
                        'listening_method, full_track_listened, issues, and observations '
                        '(aspect, start_seconds, end_seconds, note). Use narration.wav timestamps. '
                        'Revise may be submitted without listening when a concrete defect is already known.'}


def validate_audio_review(root, review, *, require_pass=True):
    packet = audio_packet(root)
    if not isinstance(review, dict) or review.get('sha256') != packet['sha256']:
        raise ValueError('Audio review is missing or stale')
    _text(review.get('reviewer'), 'audio reviewer')
    issues = review.get('issues')
    if not isinstance(issues, list) or any(not isinstance(x, str) or not x.strip() for x in issues):
        raise ValueError('Audio review needs actionable issues')
    if review.get('verdict') == 'revise':
        if not issues:
            raise ValueError('Audio revision needs actionable issues')
        if require_pass:
            raise ValueError('Audio review requests revision')
        return packet
    if review.get('verdict') != 'pass' or issues:
        raise ValueError('Audio approval cannot have unresolved issues')
    if review.get('listening_method') == 'user_acceptance':
        if review.get('user_acceptance') is not True:
            raise ValueError('User acceptance must be explicit')
        _text(review.get('approval_note'), 'user audio acceptance note')
        return packet
    if review.get('listening_verified') is not True or review.get('full_track_listened') is not True:
        raise ValueError('Actual full-track listening is required before matching')
    if review.get('listening_method') not in ('human_audio_playback', 'audio_capable_model'):
        raise ValueError('Audio review needs an actual listening method, not text or loudness')
    observations = review.get('observations')
    if not isinstance(observations, list):
        raise ValueError('Audio review needs timestamped observations')
    covered = set()
    for item in observations:
        if not isinstance(item, dict) or not isinstance(item.get('aspect'), str) or item['aspect'] not in AUDIO_ASPECTS:
            raise ValueError('Audio observation has unsupported aspect')
        start, end = item.get('start_seconds'), item.get('end_seconds')
        if (type(start) not in (int, float) or type(end) not in (int, float)
                or not 0 <= start < end <= packet['audio_seconds']):
            raise ValueError('Audio observation must be inside the listened file')
        _text(item.get('note'), 'audio observation')
        covered.add(item['aspect'])
    if covered != AUDIO_ASPECTS:
        raise ValueError('Audio review must cover intelligibility, continuity, delivery and pacing')
    return packet


def require_audio_approval(root):
    path = Path(root)/'research/audio-review.json'
    if not path.is_file():
        raise ValueError('Current audio listening review is required before matching')
    return validate_audio_review(root, json.loads(path.read_text(encoding='utf-8-sig')))
