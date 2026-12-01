"""Review gates prevent accidental old audio paths; fixtures are not listening evidence."""
import asyncio
import json
from pathlib import Path
import shutil
import wave

import pytest

from real_video_agent import audio_workflow as flow
from real_video_agent.download_support import write_json
from real_video_agent.download_support import digest
from real_video_agent.editorial_gates import validate_audio_review, audio_packet

BASE = Path(__file__).resolve().parents[1]/'docs/writing-tests/ai-weekly-narrator-20261114'


def project(tmp_path):
    root=tmp_path/'audio'
    flow.start(root,'A different topic','2026-11-14')
    # Existing fixtures represent legacy projects predating independent writing gates.
    config=flow.read(root/'episode.json')
    config.pop('require_script_development')
    config.pop('require_story_review')  # Archived pre-gate fixture.
    write_json(root/'episode.json',config)
    for name in ('brief.json','research/evidence.json',*flow.REVIEW_FILES):
        shutil.copyfile(BASE/name, root/name)
    flow.record_text_review(root)
    return root


def test_fresh_audio_compiles_selected_voice_without_legacy_tempo_or_visual_requirements(tmp_path):
    root=project(tmp_path)
    inputs=flow.compile_brief(root)
    config=flow.read(root/'episode.json'); script=flow.read(root/'script.json')
    assert script['fish_voice_id']==config['fish_voice_id']=='41aafb356afe4d46925ab37fbb588c79'
    assert script['timing_mode']=='natural' and 'target_duration_seconds' not in config
    assert 'rate' not in script and 'voice' not in script
    assert script['clauses']==[b['text'] for b in flow.read(root/'brief.json')['beats']]
    assert set(flow.REVIEW_FILES).issubset(inputs)
    assert not (root/'shot-bank.json').exists() and not (root/'voice').exists()


@pytest.mark.parametrize('removed',flow.REVIEW_FILES)
def test_missing_host_review_blocks_before_provider(tmp_path,monkeypatch,removed):
    root=project(tmp_path); (root/removed).unlink()
    async def forbidden(*a,**k): pytest.fail('Must not call provider before reviews')
    monkeypatch.setattr(flow,'prepare',forbidden)
    with pytest.raises(ValueError,match='Missing host review'):
        asyncio.run(flow.generate(root,allow_free_online=True))


def test_changed_narration_requires_new_text_review_before_spending(tmp_path,monkeypatch):
    root=project(tmp_path); brief=flow.read(root/'brief.json')
    brief['beats'][0]['text']='An unreviewed replacement claim'
    write_json(root/'brief.json',brief)
    async def forbidden(*a,**k): pytest.fail('Stale reviewed prose reached synthesis')
    monkeypatch.setattr(flow,'prepare',forbidden)
    with pytest.raises(ValueError): asyncio.run(flow.generate(root,allow_free_online=True))
    assert not (root/'voice').exists()


def test_cannot_disable_continuity_gate_or_reuse_legacy_project(tmp_path):
    root=project(tmp_path); config=flow.read(root/'episode.json')
    config['require_continuity_review']=False; write_json(root/'episode.json',config)
    with pytest.raises(ValueError,match='all editorial gates'): flow.compile_brief(root)


def test_changes_during_synthesis_cannot_be_delivered_with_stale_review(tmp_path,monkeypatch):
    root=project(tmp_path)
    async def changed(*a,**k):
        (root/'research/fact-check.md').write_text('changed while provider was running',encoding='utf-8')
        return {'tempo_ratio':1.0}
    monkeypatch.setattr(flow,'prepare',changed)
    with pytest.raises(ValueError,match='changed during synthesis'):
        asyncio.run(flow.generate(root,allow_free_online=True))
    assert flow.read(root/'research/audio-state.json')['status']=='inputs_changed_during_synthesis'
    assert not (root/'delivery').exists()


def test_provider_failure_is_recorded_without_arbitrary_exception_body(tmp_path,monkeypatch):
    root=project(tmp_path)
    async def broken(*a,**k): raise RuntimeError('sensitive diagnostic must not enter public report')
    monkeypatch.setattr(flow,'prepare',broken)
    with pytest.raises(RuntimeError): asyncio.run(flow.generate(root,allow_free_online=True))
    record=(root/'research/synthesis-attempts.json').read_text(encoding='utf-8')
    assert 'RuntimeError' in record and 'sensitive diagnostic' not in record


def test_online_generation_requires_explicit_selection(tmp_path):
    with pytest.raises(ValueError,match='free-online'): asyncio.run(flow.generate(tmp_path))


@pytest.mark.parametrize('change',['notes','missing'])
def test_fact_review_binding_cannot_be_reused_for_changed_notes(tmp_path,change):
    root=project(tmp_path)
    if change=='missing': (root/'research/text-review-binding.json').unlink()
    else: (root/'research/fact-check.md').write_text('new unreviewed conclusion',encoding='utf-8')
    with pytest.raises(ValueError,match='binding missing or stale'): flow.compile_brief(root)


def test_promote_preserves_approved_voice_and_uses_user_acceptance_gate(tmp_path):
    source=project(tmp_path)
    flow.compile_brief(source)
    script=flow.read(source/'script.json')
    (source/'voice').mkdir(exist_ok=True)
    with wave.open(str(source/'voice/narration.wav'),'wb') as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(8000);f.writeframes(b'\x01\x00'*8000)
    write_json(source/'voice/timing.json',dict(sha256=digest(source/'voice/narration.wav'),
        retiming=dict(total_duration_seconds=1.05),clauses=[dict(text=t) for t in script['clauses']]))
    # Promotion needs timing/script/brief clause identity; the WAV itself stays exact.
    original={name:digest(source/name) for name in ('script.json','voice/timing.json','voice/narration.wav')}
    dest=tmp_path/'video'
    acceptance='这版听着好多了，就用这版配音继续做成视频。'
    state=flow.promote(source,dest,user_acceptance=acceptance)
    assert state['pending']['kind']=='research'
    assert {name:digest(dest/name) for name in original}==original
    assert flow.read(dest/'episode.json')['audio_promoted'] is True
    assert flow.read(dest/'episode.json')['max_duration_seconds']>=1.05
    approval=flow.read(dest/'research/audio-review.json')
    assert approval['approval_note']==acceptance
    assert approval['listening_method']=='user_acceptance'
    assert 'observations' not in approval and 'listening_verified' not in approval
    validate_audio_review(dest,approval)


def test_promote_requires_explicit_acceptance_text(tmp_path):
    with pytest.raises(TypeError):
        flow.promote(tmp_path/'audio',tmp_path/'video')


def test_user_acceptance_gate_requires_explicit_flag(tmp_path):
    (tmp_path/'voice').mkdir()
    with wave.open(str(tmp_path/'voice/narration.wav'),'wb') as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(8000);f.writeframes(b'\x01\x00'*8000)
    write_json(tmp_path/'script.json',{'clauses':['x']})
    write_json(tmp_path/'voice/timing.json',{'sha256':digest(tmp_path/'voice/narration.wav')})
    review=dict(sha256=audio_packet(tmp_path)['sha256'],reviewer='user',verdict='pass',issues=[],
        listening_method='user_acceptance',approval_note='Use this audio.')
    with pytest.raises(ValueError,match='explicit'):
        validate_audio_review(tmp_path,review)


def test_new_audio_requires_independent_writing_reviews_before_provider(tmp_path, monkeypatch):
    root=project(tmp_path)
    # Replace only the config with a new entry-point config; keep valid legacy
    # prose/self-review to prove it cannot silently bypass independent reviews.
    fresh=tmp_path/'fresh'
    flow.start(fresh,'New audio','2026-11-16')
    config=flow.read(fresh/'episode.json')
    assert config['require_script_development'] is True
    write_json(root/'episode.json',config)
    flow.record_text_review(root)
    async def forbidden(*args, **kwargs):
        pytest.fail('Independent writing review must precede provider call')
    monkeypatch.setattr(flow,'prepare',forbidden)
    with pytest.raises(FileNotFoundError):
        asyncio.run(flow.generate(root,allow_free_online=True))
    assert not (root/'voice').exists()


def test_legacy_audio_without_independent_gate_remains_compatible(tmp_path):
    root=project(tmp_path)
    assert 'require_script_development' not in flow.read(root/'episode.json')
    flow.compile_brief(root)
    assert (root/'script.json').is_file()
