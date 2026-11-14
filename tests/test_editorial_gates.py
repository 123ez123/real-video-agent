"""Regression handoffs; synthetic audio is never claimed as listened-to output."""
from copy import deepcopy
import runpy
import wave

import pytest

from real_video_agent import autopilot as flow
from real_video_agent.download_support import digest, write_json
from real_video_agent.editorial_gates import (
    AUDIO_ASPECTS, AUDIO_INPUTS, audio_packet, continuity_check, validate_audio_review,
)
from real_video_agent.narrative_quality import narrative_review_sha256, validate_narrative_quality


def text_fixture():
    brief, evidence = runpy.run_path('tests/test_narrative_quality.py')['reviewed']()
    brief['narrative_plan']['continuity'] = {
        'throughline': '先明确整理采访的目标，再决定保留什么。',
        'sections': [
            {'id': 'question', 'beat_indices': [0], 'question': '要解决什么？', 'contribution': '提出问题。'},
            {'id': 'answer', 'beat_indices': [1], 'question': '如何选取？', 'contribution': '说明操作。'},
        ],
        'transitions': [{'from_section': 'question', 'to_section': 'answer',
                         'boundary_beats': [0, 1], 'relation': 'progression',
                         'handoff': '由目标进入选择。', 'reason_to_continue': '下一段解释如何选择。'}],
    }
    check = continuity_check(brief, require_review=False)['boundaries'][0]
    brief['narrative_review']['continuity_checks'] = [{**check, 'verdict': 'pass', 'observation': 'Synthetic test only.'}]
    brief['narrative_review']['sha256'] = narrative_review_sha256(brief, evidence)
    return brief, evidence


def test_required_continuity_blocks_old_nonempty_bridge_only_review():
    brief, evidence = runpy.run_path('tests/test_narrative_quality.py')['reviewed']()
    assert validate_narrative_quality(brief, evidence)['host_review_current']
    with pytest.raises(ValueError, match='continuity outline is required'):
        validate_narrative_quality(brief, evidence, continuity_required=True)


@pytest.mark.parametrize('defect', ['missing_boundary', 'wrong_pair', 'wrong_beat', 'gap', 'missing_review', 'stale_excerpt', 'revise', 'hidden_chapter'])
def test_bad_transitions_cannot_pass_even_with_updated_top_level_hash(defect):
    brief, evidence = text_fixture()
    plan = brief['narrative_plan']['continuity']
    if defect == 'missing_boundary': plan['transitions'] = []
    elif defect == 'wrong_pair': plan['transitions'][0]['from_section'] = 'answer'
    elif defect == 'wrong_beat': plan['transitions'][0]['boundary_beats'] = [1, 0]
    elif defect == 'gap': plan['sections'][1]['beat_indices'] = [0]
    elif defect == 'missing_review': brief['narrative_review']['continuity_checks'] = []
    elif defect == 'stale_excerpt': brief['beats'][1]['text'] = '已经改了的旁白。'
    elif defect == 'revise': brief['narrative_review']['continuity_checks'][0]['verdict'] = 'revise'
    else:
        brief['beats'][0]['chapter_id'] = 'one'; brief['beats'][1]['chapter_id'] = 'two'
        plan['sections'] = [{**plan['sections'][0], 'beat_indices': [0, 1]}]
        plan['transitions'] = []; brief['narrative_review']['continuity_checks'] = []
    brief['narrative_review']['sha256'] = narrative_review_sha256(brief, evidence)
    with pytest.raises(ValueError):
        validate_narrative_quality(brief, evidence, continuity_required=True)


def test_parallel_stories_are_allowed_without_fabricating_causation():
    brief, evidence = text_fixture()
    brief['narrative_plan']['continuity']['transitions'][0]['relation'] = 'parallel'
    brief['narrative_review']['sha256'] = narrative_review_sha256(brief, evidence)
    before = deepcopy(brief)
    result = validate_narrative_quality(brief, evidence, continuity_required=True)
    assert result['continuity']['host_review_current']
    assert not result['continuity']['semantic_quality_verified_by_program']
    assert before == brief


def audio_fixture(root):
    (root/'voice').mkdir(exist_ok=True)
    with wave.open(str(root/'voice/narration.wav'), 'wb') as w:
        w.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        w.writeframes(b'\0\0' * 8000)
    write_json(root/'script.json', {'clauses': ['Offline synthetic fixture.']})
    write_json(root/'voice/timing.json', {'sha256': digest(root/'voice/narration.wav'), 'start_offset': .35})


def reviewed_audio(root):
    return dict(sha256=audio_packet(root)['sha256'], reviewer='synthetic_fixture_not_actual_listening',
                verdict='pass', issues=[], listening_verified=True, full_track_listened=True,
                listening_method='human_audio_playback', observations=[
                    dict(aspect=a, start_seconds=0, end_seconds=1, note='Synthetic protocol fixture, not listening evidence.')
                    for a in sorted(AUDIO_ASPECTS)])


@pytest.mark.parametrize('defect', ['unheard', 'asr', 'partial', 'missing_aspect', 'bad_time', 'changed_script', 'changed_audio'])
def test_unheard_incomplete_or_changed_audio_is_rejected(tmp_path, defect):
    audio_fixture(tmp_path); review = reviewed_audio(tmp_path)
    if defect == 'unheard': review['listening_verified'] = False
    elif defect == 'asr': review['listening_method'] = 'ASR'
    elif defect == 'partial': review['full_track_listened'] = False
    elif defect == 'missing_aspect': review['observations'].pop()
    elif defect == 'bad_time': review['observations'][0]['end_seconds'] = 2
    elif defect == 'changed_script': write_json(tmp_path/'script.json', {'clauses': ['Changed.']})
    else: (tmp_path/'voice/narration.wav').write_bytes(b'changed')
    with pytest.raises(ValueError): validate_audio_review(tmp_path, review)


def setup_flow(root):
    flow.start(root, 'Offline audio gate fixture', '2026-11-14', model_review=False, free_online=True)
    config = flow.read(root/'episode.json'); config['require_audio_review'] = True
    write_json(root/'episode.json', config)
    state = flow.read(root/'flow/state.json'); state.update(stage='compile', pending=None)
    write_json(root/'flow/state.json', state)


def submit_audio(root, job, review):
    return flow.submit(root, dict(job_id=job['id'], worker='active_agent', status='done',
        summary='Synthetic protocol fixture only', artifacts=list(AUDIO_INPUTS), review=review))


def test_controller_waits_before_matching_and_reuses_current_voice_after_approval(tmp_path, monkeypatch):
    setup_flow(tmp_path); calls = []
    monkeypatch.setattr(flow.episode, 'compile_brief', lambda r: calls.append('compile'))
    async def prepare(root, **kw): calls.append('voice'); audio_fixture(root)
    monkeypatch.setattr(flow, 'prepare', prepare)
    monkeypatch.setattr(flow.episode, 'match', lambda r: calls.append('match'))
    monkeypatch.setattr(flow, 'render', lambda r: (_ for _ in ()).throw(ValueError('End synthetic test at render')))
    state = flow.advance(tmp_path)
    assert state['pending']['kind'] == 'audio_review'
    assert calls == ['compile', 'voice']
    assert flow.advance(tmp_path) == state
    review = reviewed_audio(tmp_path); review['listening_verified'] = False
    with pytest.raises(ValueError, match='listening'): submit_audio(tmp_path, state['pending'], review)
    assert flow.read(tmp_path/'flow/state.json')['pending']['id'] == state['pending']['id']
    submit_audio(tmp_path, state['pending'], reviewed_audio(tmp_path))
    flow.advance(tmp_path)
    assert calls == ['compile', 'voice', 'match']


def test_audio_revision_archives_inputs_and_sends_repair_without_matching(tmp_path):
    setup_flow(tmp_path); audio_fixture(tmp_path)
    state = flow.read(tmp_path/'flow/state.json'); state['stage'] = 'match'
    write_json(tmp_path/'flow/state.json', state)
    state = flow.advance(tmp_path)
    review = dict(sha256=state['pending']['payload']['sha256'], reviewer='synthetic', verdict='revise', issues=['Synthetic discontinuity.'])
    rejected = submit_audio(tmp_path, state['pending'], review)
    assert rejected['stage'] == 'repair'
    assert (tmp_path/f'flow/revisions/{state["pending"]["id"]}-audio/voice/narration.wav').is_file()
    assert flow.advance(tmp_path)['pending']['kind'] == 'repair'


def test_changed_pending_audio_reissues_job_and_old_approval_cannot_submit(tmp_path):
    setup_flow(tmp_path); audio_fixture(tmp_path)
    state = flow.read(tmp_path/'flow/state.json'); state['stage'] = 'match'
    write_json(tmp_path/'flow/state.json', state)
    old = flow.advance(tmp_path)['pending']; review = reviewed_audio(tmp_path)
    write_json(tmp_path/'script.json', {'clauses': ['Modified fixture.']})
    new = flow.advance(tmp_path)['pending']
    assert new['id'] != old['id']
    with pytest.raises(ValueError, match='Stale'): submit_audio(tmp_path, old, review)
