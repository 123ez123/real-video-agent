"""Structural chapter planning and measured chapter timing for longform films.

These checks validate references and timing only; they do not judge whether
chapter titles, questions, answers, transitions, or sources are semantically sound.
"""
import math


def _positive(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(f'{label} must be a positive finite number')
    return float(value)


def _nonempty(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{label} must be a nonempty string')
    return value.strip()


def validate_chapters(brief, config):
    """Validate chapter references and return a compact beat/source index."""
    if not isinstance(brief, dict) or not isinstance(config, dict):
        raise ValueError('Brief and config must be objects')
    target = config.get('target_duration_seconds')
    longform = target is not None and _positive(target, 'Target duration') > 90
    raw = brief.get('chapters')
    if raw is None:
        if longform:
            raise ValueError('Longform brief requires 3..8 chapters')
        return {'enabled': False, 'chapters': []}
    if not isinstance(raw, list) or not 3 <= len(raw) <= 8:
        raise ValueError('Chapters must be a list of 3..8 entries')
    if not isinstance(brief.get('beats'), list) or not brief['beats']:
        raise ValueError('Chapter plan requires a nonempty beat list')

    chapter_ids = []
    chapter_rows = []
    targets = []
    for chapter in raw:
        if not isinstance(chapter, dict):
            raise ValueError('Each chapter must be an object')
        cid = _nonempty(chapter.get('id'), 'Chapter id')
        if cid in chapter_ids:
            raise ValueError('Chapter IDs must be unique')
        chapter_ids.append(cid)
        for field in ('title', 'question', 'answer', 'transition'):
            _nonempty(chapter.get(field), f'Chapter {cid} {field}')
        if 'target_seconds' not in chapter:
            raise ValueError(f'Chapter {cid} requires target_seconds')
        targets.append(_positive(chapter['target_seconds'], f'Chapter {cid} target_seconds'))
        chapter_rows.append({'id': cid, 'beat_indices': [], 'source_ids': set()})
    if target is not None and not (float(target) * .85 <= sum(targets) <= float(target) * 1.15):
        raise ValueError('Chapter target_seconds sum must be within 15% of target duration')

    lookup = {cid: i for i, cid in enumerate(chapter_ids)}
    previous = -1
    for index, beat in enumerate(brief['beats']):
        if not isinstance(beat, dict):
            raise ValueError('Each beat must be an object')
        cid = beat.get('chapter_id')
        if not isinstance(cid, str) or not cid.strip() or cid not in lookup:
            if longform or raw:
                raise ValueError(f'Beat {index} references a missing chapter')
        chapter_index = lookup[cid]
        if chapter_index < previous:
            raise ValueError('Beat chapter references must be contiguous and cannot return to an earlier chapter')
        if previous >= 0 and chapter_index > previous + 1:
            raise ValueError('Beat chapter references cannot skip a chapter')
        previous = chapter_index
        sources = beat.get('source_ids')
        if not isinstance(sources, list) or not sources or any(not isinstance(s, str) or not s.strip() for s in sources):
            raise ValueError(f'Beat {index} needs nonempty source_ids')
        chapter_rows[chapter_index]['beat_indices'].append(index)
        chapter_rows[chapter_index]['source_ids'].update(s.strip() for s in sources)

    for row in chapter_rows:
        if len(row['beat_indices']) < 2:
            raise ValueError(f'Chapter {row["id"]} needs at least two beats')
        if not row['source_ids']:
            raise ValueError(f'Chapter {row["id"]} needs supporting source IDs')
        row['source_ids'] = sorted(row['source_ids'])
    return {'enabled': True, 'target_duration_seconds': target,
            'chapter_target_seconds': sum(targets),
            'chapters': chapter_rows}


def chapter_timeline(brief, timing, config=None):
    """Map frame-quantized editorial sections onto chapters, including holds."""
    if not isinstance(brief, dict) or not isinstance(timing, dict):
        raise ValueError('Brief and timing must be objects')
    chapters = brief.get('chapters')
    beats = brief.get('beats')
    clauses = timing.get('clauses')
    if not isinstance(chapters, list) or not chapters or not isinstance(beats, list) or not isinstance(clauses, list):
        raise ValueError('Chapter timeline requires chapters, beats and measured clauses')
    if len(beats) != len(clauses):
        raise ValueError('Measured clause count must match beat count')
    index = {}
    for i, chapter in enumerate(chapters):
        if not isinstance(chapter, dict) or not isinstance(chapter.get('id'), str) or not chapter['id'].strip() or chapter['id'] in index:
            raise ValueError('Chapter IDs must be present and unique')
        index[chapter['id']] = i
    chapter_for_beat = []
    for i, beat in enumerate(beats):
        if not isinstance(beat, dict) or not isinstance(beat.get('chapter_id'), str) or beat['chapter_id'] not in index:
            raise ValueError(f'Missing chapter reference for beat {i}')
        chapter_for_beat.append(index[beat['chapter_id']])
    from .editorial_timeline import section_windows
    windows = section_windows(timing)
    if any(not 0 <= window['clause'] < len(beats) for window in windows):
        raise ValueError('Editorial window references an unknown beat')
    groups = [[] for _ in chapters]
    for window in windows:
        groups[chapter_for_beat[window['clause']]].append(window)
    targets = [_positive(ch.get('target_seconds'), f'Chapter {ch.get("id")} target_seconds') for ch in chapters]
    target = _positive(config.get('target_duration_seconds'), 'Target duration') if config and 'target_duration_seconds' in config else sum(targets)
    actual = timing.get('total_duration_seconds', timing.get('retiming', {}).get('total_duration_seconds'))
    actual = _positive(actual, 'Measured total duration')
    if not .90 * target <= actual <= 1.05 * target:
        raise ValueError('Measured film duration must be within 90..105% of chapter target')
    if config and 'max_duration_seconds' in config and actual > _positive(config['max_duration_seconds'], 'Maximum duration'):
        raise ValueError('Measured film duration exceeds configured maximum')
    rows = []
    expected_start = 0
    for chapter, group, chapter_target in zip(chapters, groups, targets):
        if not group:
            raise ValueError(f'Chapter {chapter["id"]} has no measured beats')
        start_frame, end_frame = expected_start, group[-1]['end_frame']
        if group[0]['start_frame'] != start_frame:
            raise ValueError('Editorial chapter sections must form a continuous timeline')
        start, end = start_frame / 30, end_frame / 30
        rows.append({'id': chapter['id'], 'title': chapter['title'], 'question': chapter['question'],
                     'answer': chapter['answer'], 'transition': chapter['transition'],
                     'target_seconds': chapter_target, 'start_frame': start_frame, 'end_frame': end_frame,
                     'start_seconds': start, 'end_seconds': end, 'duration_seconds': end - start,
                     'original_audio_seconds': sum((w['end_frame']-w['start_frame'])/30 for w in group if w['mode']=='original')})
        expected_start = end_frame
    film_end = round(actual * 30)
    if rows[-1]['end_frame'] != film_end:
        raise ValueError('Final chapter must include the complete end hold')
    return {'target_seconds': target, 'actual_seconds': actual, 'chapters': rows}
