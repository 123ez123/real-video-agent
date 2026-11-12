"""Evidence gates for recent-model reviews; dates are explicit editorial inputs."""
from datetime import date


def release_check(topic, evidence, config):
    release = topic.get('release', {})
    for key in ('model_version', 'date', 'event', 'source_id'):
        if not release.get(key):
            raise ValueError(f'Model release lacks {key}')
    source = evidence.get(release['source_id'], {})
    if source.get('kind') != 'primary' or not source.get('original_page_read'):
        raise ValueError('Model release needs a read primary source')
    if source.get('model_version') != release['model_version'] or source.get('release_date') != release['date']:
        raise ValueError('Release date/version differs from primary evidence')
    if release['event'] not in ('model_release', 'public_preview', 'general_availability', 'weights_release'):
        raise ValueError('Unknown release event; distinguish launch, preview and weights')
    age = (date.fromisoformat(config['as_of_date']) - date.fromisoformat(release['date'])).days
    if not 0 <= age <= config.get('recent_days', 30):
        raise ValueError('Release is future-dated or outside recent window')
    return {'age_days': age, **release}


def validate_review(brief, topic, evidence, config):
    release = release_check(topic, evidence, config)
    if not brief.get('review_scope') or not brief.get('limitations'):
        raise ValueError('Model review needs a bounded scope and limitations')
    sides = set()
    for beat in brief['beats']:
        if beat.get('assessment') not in ('strength', 'weakness'):
            continue
        sides.add(beat['assessment'])
        if not beat.get('claim_basis') in ('creator_report', 'observed_output', 'editorial_inference', 'official_claim'):
            raise ValueError('Assessment must distinguish report, observation and inference')
        if not beat.get('scope') or not beat.get('caveat'):
            raise ValueError('Assessment lacks scope or caveat')
        rows = [evidence[s] for s in beat['source_ids']]
        if any(s.get('model_version') != release['model_version'] for s in rows):
            raise ValueError('Assessment uses a different or unverified model version')
        if beat['claim_basis'] == 'creator_report' and not beat.get('attributed'):
            raise ValueError('Creator report requires explicit attribution')
        test_sources = [s for s in rows if s['kind'] in ('community', 'creator_test')]
        if not test_sources or any(not s.get('test_conditions') for s in test_sources):
            raise ValueError('Strength/weakness needs test conditions, including unknowns')
        if not beat.get('visual_source_ids') or not set(beat['visual_source_ids']) <= set(beat['source_ids']):
            raise ValueError('Assessment footage must be bound to supporting sources')
    if sides != {'strength', 'weakness'}:
        raise ValueError('Model review requires both strength and weakness evidence')
    for beat in brief['beats']:
        sid = beat.get('community_source_id')
        if sid:
            source=evidence[sid]
            target=source.get('discusses_source_id',sid)
            if target!=sid:
                if target not in beat['source_ids'] or source.get('reply_to_url')!=evidence[target]['url']:
                    raise ValueError('Comment must be bound to its observed parent test post')
            if beat.get('visual_source_ids') != [target]:
                raise ValueError('Original post screenshot must accompany its own test footage')
    return {'release': release, 'scope': brief['review_scope'], 'limitations': brief['limitations'], 'assessments': sorted(sides)}
