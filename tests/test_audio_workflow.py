"""Review gates prevent accidental old audio paths; fixtures are not listening evidence."""
import asyncio
import json
from pathlib import Path
import shutil

import pytest

from real_video_agent import audio_workflow as flow
from real_video_agent.download_support import write_json

BASE = Path(__file__).resolve().parents[1]/'docs/writing-tests/ai-weekly-narrator-20261114'


def project(tmp_path):
    root=tmp_path/'audio'
    flow.start(root,'A different topic','2026-11-14')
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
