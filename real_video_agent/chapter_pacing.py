"""Validate chapter pacing structure and derive chapter-card insertion points.

This module checks references and presentation metadata only. It does not judge
whether a chapter is engaging or whether its evidence supports the prose.
"""
import math


ROLES = frozenset({'opening', 'main', 'closing'})


def _nonempty_text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{label} must be nonempty text')
    return value


def _beat_index(value, beats, label):
    if type(value) is not int or not 0 <= value < len(beats):
        raise ValueError(f'{label} must reference a valid beat index')
    return value


def _source_backed_beat(index, beats, label):
    sources = beats[index].get('source_ids')
    if not isinstance(sources, list) or not sources or any(
        not isinstance(source, str) or not source.strip() for source in sources
    ):
        raise ValueError(f'{label} beat {index} must reference nonempty source_ids')


def _entrance(row, chapter_index):
    entrance = row.get('entrance')
    if entrance is None:
        return None
    if not isinstance(entrance, dict):
        raise ValueError('Chapter entrance must be an object')
    title = entrance.get('title')
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 24:
        raise ValueError('Chapter entrance title must contain 1 to 24 characters')
    kicker = entrance.get('kicker', '')
    if not isinstance(kicker, str) or len(kicker) > 32:
        raise ValueError('Chapter entrance kicker must be text of at most 32 characters')
    duration = entrance.get('duration_seconds')
    if isinstance(duration, bool) or not isinstance(duration, (int, float)):
        raise ValueError('Chapter entrance duration_seconds must be a finite number from 2 to 5')
    if not math.isfinite(duration) or not 2 <= duration <= 5:
        raise ValueError('Chapter entrance duration_seconds must be a finite number from 2 to 5')
    if chapter_index == 0:
        raise ValueError('The opening chapter cannot have an entrance card')
    return {
        'title': title.strip(),
        'kicker': kicker,
        'duration_seconds': round(float(duration) * 30) / 30,
    }


def compile_chapter_pacing(brief, config):
    """Validate the optional pacing contract and derive chapter title shots.

    Legacy briefs remain disabled unless explicitly required. Supplying a
    chapter_pacing plan opts into validation even when config is false.
    """
    if not isinstance(brief, dict) or not isinstance(config, dict):
        raise ValueError('Chapter pacing needs brief and config objects')
    plan = brief.get('narrative_plan')
    has_plan = isinstance(plan, dict) and 'chapter_pacing' in plan
    required = config.get('require_chapter_pacing', False)
    if type(required) is not bool:
        raise ValueError('require_chapter_pacing must be a boolean')
    if not has_plan:
        if required:
            raise ValueError('Required narrative_plan.chapter_pacing is missing')
        return {'enabled': False, 'chapter_titles': []}

    chapters = brief.get('chapters')
    beats = brief.get('beats')
    rows = plan['chapter_pacing']
    if not isinstance(chapters, list) or not chapters:
        raise ValueError('Chapter pacing requires a nonempty chapters list')
    if not isinstance(beats, list) or not beats:
        raise ValueError('Chapter pacing requires a nonempty beats list')
    if not isinstance(rows, list) or len(rows) != len(chapters):
        raise ValueError('Chapter pacing must cover every chapter exactly once')

    chapter_ids = [c.get('id') if isinstance(c, dict) else None for c in chapters]
    if any(not isinstance(cid, str) or not cid for cid in chapter_ids):
        raise ValueError('Every chapter must have a nonempty id')
    if len(set(chapter_ids)) != len(chapter_ids):
        raise ValueError('Chapter ids must be unique')
    beat_chapters = []
    for beat in beats:
        if not isinstance(beat, dict) or not isinstance(beat.get('chapter_id'), str):
            raise ValueError('Every beat must have a chapter_id')
        beat_chapters.append(beat['chapter_id'])

    seen = set()
    titles = []
    main_count = 0
    for chapter_index, (row, expected_id) in enumerate(zip(rows, chapter_ids)):
        if not isinstance(row, dict):
            raise ValueError('Each chapter_pacing row must be an object')
        chapter_id = row.get('chapter_id')
        if not isinstance(chapter_id, str) or not chapter_id:
            raise ValueError('Chapter pacing chapter_id must be nonempty text')
        if chapter_id in seen:
            raise ValueError('Chapter pacing chapter_ids must be unique')
        seen.add(chapter_id)
        if chapter_id != expected_id:
            raise ValueError('Chapter pacing rows must match chapter order and coverage')
        role = row.get('role')
        if not isinstance(role, str) or role not in ROLES:
            raise ValueError('Chapter pacing role must be opening, main, or closing')
        main_count += role == 'main'
        case_beats = row.get('case_beats')
        if not isinstance(case_beats, list) or not case_beats:
            raise ValueError('Each chapter needs nonempty case_beats')
        checked_cases = [_beat_index(i, beats, 'case_beats') for i in case_beats]
        if len(set(checked_cases)) != len(checked_cases):
            raise ValueError('case_beats cannot repeat an index')
        for index in checked_cases:
            if beat_chapters[index] != chapter_id:
                raise ValueError('case_beats must reference beats in their chapter')
            _source_backed_beat(index, beats, 'case')
        payoff = _beat_index(row.get('payoff_beat'), beats, 'payoff_beat')
        if beat_chapters[payoff] != chapter_id:
            raise ValueError('payoff_beat must reference a beat in its chapter')
        if payoff < min(checked_cases):
            raise ValueError('payoff_beat must be at or after the earliest case beat')
        _source_backed_beat(payoff, beats, 'payoff')
        _nonempty_text(row.get('bridge'), 'Chapter bridge')
        entrance = _entrance(row, chapter_index)
        if role == 'main' and entrance is None:
            raise ValueError('Main chapters require an entrance card')
        if entrance is not None:
            titles.append({
                'before_clause': beat_chapters.index(chapter_id),
                'chapter_id': chapter_id,
                'number': len(titles) + 1,
                **entrance,
            })

    if main_count == 0:
        raise ValueError('Chapter pacing needs at least one main chapter')
    return {'enabled': True, 'chapter_titles': titles}
