import asyncio
import io
import json
from pathlib import Path
import shutil
import subprocess
import pytest
from real_video_agent import preview_status as p,minute_voice as v,fish_voice
from real_video_agent.download_support import write_json
from test_fish_voice import fish_script,wav_bytes,sse


def script(root,**kw):
    s=fish_script(**kw);write_json(root/'script.json',s);return s


def fake_voice(monkeypatch):
    audio=wav_bytes(3);calls=[]
    def synth(config):
        calls.append(config)
        units,_=fish_voice._text_units(config['text'])
        return fish_voice._read_stream(io.BytesIO(sse(audio,0,0,3,[(units,.1,2.8)])),config['text'])
    monkeypatch.setattr(fish_voice,'synthesize',synth)
    monkeypatch.setattr(v,'command',lambda args:Path(args[-1]).write_bytes(audio))
    return calls


def test_partial_resume_and_scoped_voice_edit(tmp_path,monkeypatch):
    calls=fake_voice(monkeypatch);script(tmp_path)
    asyncio.run(v.prepare(tmp_path,allow_free_online=True));assert len(calls)==2
    assert p.voice_plan(tmp_path)['needs_synthesis']==[]
    # Restarted process reads disk; no state or network credential required.
    monkeypatch.delenv('FISH_API_KEY',raising=False)
    assert p.preflight(tmp_path)['ready_for_local_work']
    s=script(tmp_path);s['clauses'][1]='只改这一句。';write_json(tmp_path/'script.json',s)
    plan=p.voice_plan(tmp_path);assert plan['reusable']==[0] and plan['needs_synthesis']==[1]
    asyncio.run(v.prepare(tmp_path,allow_free_online=True));assert len(calls)==3
    assert calls[-1]['text']=='只改这一句。'
    asyncio.run(v.prepare(tmp_path,allow_free_online=True));assert len(calls)==3
    # Gap-only revision reassembles without resynthesis.
    s['prosody']=[{'intent':'hook','gap_seconds':.22},'verdict'];write_json(tmp_path/'script.json',s)
    assert p.voice_plan(tmp_path)['needs_synthesis']==[]
    asyncio.run(v.prepare(tmp_path,allow_free_online=True));assert len(calls)==3
    # A crashed JSON write is recoverable; only damaged clause is regenerated.
    (tmp_path/'voice/000.json').write_text('{')
    assert p.voice_plan(tmp_path)['needs_synthesis']==[0]
    asyncio.run(v.prepare(tmp_path,allow_free_online=True));assert len(calls)==4


def test_tampered_audio_or_boundaries_are_not_reusable(tmp_path,monkeypatch):
    calls=fake_voice(monkeypatch);script(tmp_path);asyncio.run(v.prepare(tmp_path,allow_free_online=True))
    (tmp_path/'voice/000-fish.wav').write_bytes(b'changed')
    rec=json.loads((tmp_path/'voice/001.json').read_text());rec['boundaries'][0]['offset']+=1
    write_json(tmp_path/'voice/001.json',rec)
    assert p.voice_plan(tmp_path)['needs_synthesis']==[0,1]


def test_status_missing_and_malformed_inputs_does_not_leak(tmp_path,monkeypatch):
    monkeypatch.setenv('FISH_API_KEY','private-test-marker')
    (tmp_path/'script.json').write_text('{')
    result=p.status(tmp_path)
    assert result['next_action']=='repair_voice_inputs'
    assert 'private-test-marker' not in json.dumps(result)
    assert not (tmp_path/'flow').exists()


def movie(root):
    path=root/'preview.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=s=160x90:r=30','-t','0.2','-c:v','libx264','-threads','1',str(path)],check=True,capture_output=True)
    return path


@pytest.mark.skipif(not shutil.which('ffmpeg'),reason='Real media integration')
def test_register_recover_and_stale_preview_never_approves(tmp_path):
    script(tmp_path);movie(tmp_path);(tmp_path/'flow').mkdir()
    write_json(tmp_path/'flow/state.json',{'stage':'research','status':'awaiting_agent_tools'})
    original=(tmp_path/'flow/state.json').read_bytes()
    registered=p.register_preview(tmp_path,'preview.mp4')
    assert registered['technical_decode']=='passed'
    assert p.status(tmp_path)['preview']['status']=='preview_ready_unreviewed'
    assert p.status(tmp_path)['preview']['formal_acceptance'] is False
    assert (tmp_path/'flow/state.json').read_bytes()==original
    s=json.loads((tmp_path/'script.json').read_text());s['clauses'][0]='修订。';write_json(tmp_path/'script.json',s)
    assert p.status(tmp_path)['preview']['status']=='preview_stale'
    with pytest.raises(ValueError,match='unchanged preview'):
        p.register_preview(tmp_path,'preview.mp4')
    (tmp_path/'preview.mp4').write_bytes(b'changed')
    assert p.status(tmp_path)['preview']['status']=='preview_stale'


def test_path_escape_and_symlinks_rejected(tmp_path):
    with pytest.raises(ValueError):p.register_preview(tmp_path,'../outside.mp4')
    (tmp_path/'escape').symlink_to(tmp_path.parent,target_is_directory=True)
    with pytest.raises(ValueError):p.fingerprint(tmp_path,['escape/private'])


def test_invalid_checkpoint_is_safe(tmp_path):
    script(tmp_path);(tmp_path/'flow').mkdir();write_json(tmp_path/'flow/preview.json',{'schema':'engineering-preview/v1','artifact':'../../secret'})
    assert p.status(tmp_path)['preview']['status']=='invalid_checkpoint'


@pytest.mark.parametrize('name',['script.json','flow/state.json','flow/preview.json'])
def test_nonobject_json_is_safe(tmp_path,name):
    script(tmp_path);path=tmp_path/name;path.parent.mkdir(exist_ok=True);path.write_text('[]')
    result=p.status(tmp_path)
    assert isinstance(result,dict)


def test_stale_brief_needs_compile_before_voice_reuse(tmp_path,monkeypatch):
    fake_voice(monkeypatch);script(tmp_path);asyncio.run(v.prepare(tmp_path,allow_free_online=True))
    write_json(tmp_path/'brief.json',{'beats':[{'text':'different'}]})
    result=p.status(tmp_path)
    assert not result['preflight']['ready_for_local_work']
    assert result['next_action']=='compile_current_brief'


def test_cache_symlink_escape_rejected(tmp_path):
    script(tmp_path);(tmp_path/'voice').symlink_to(tmp_path.parent,target_is_directory=True)
    assert p.status(tmp_path)['next_action']=='repair_voice_inputs'


def test_untrusted_state_values_not_exported(tmp_path):
    script(tmp_path);(tmp_path/'flow').mkdir()
    write_json(tmp_path/'flow/state.json',{'stage':'private-value','status':{'secret':'bad'}})
    result=p.status(tmp_path)
    assert result['formal_controller']=={'stage':'unknown','status':'unknown'}
    assert 'private-value' not in json.dumps(result)


def test_missing_credential_is_blocker_not_generate_instruction(tmp_path,monkeypatch):
    script(tmp_path)
    monkeypatch.setattr(fish_voice,'api_key',lambda: (_ for _ in ()).throw(fish_voice.FishVoiceError('credentials','missing')))
    assert p.status(tmp_path)['next_action']=='resolve_preflight_blockers'


def test_pause_only_brief_revision_needs_compile_not_remote_voice(tmp_path,monkeypatch):
    fake_voice(monkeypatch);s=script(tmp_path);asyncio.run(v.prepare(tmp_path,allow_free_online=True))
    beats=[{'text':text} for text in s['clauses']];beats[0]['original_after']={'duration':2}
    write_json(tmp_path/'brief.json',{'beats':beats})
    result=p.status(tmp_path)
    assert result['next_action']=='compile_current_brief'
    assert result['preflight']['voice']['needs_synthesis']==[]


def test_malformed_nested_pause_is_safe(tmp_path):
    s=script(tmp_path)
    write_json(tmp_path/'brief.json',{'beats':[{'text':x,'original_after':None} for x in s['clauses']]})
    assert p.status(tmp_path)['next_action']=='compile_current_brief'


def test_readable_progress_counts_not_fake_approval(tmp_path):
    script(tmp_path);text=p.readable(p.status(tmp_path))
    assert '0/2 段可复用' in text and '1, 2' in text
    assert '不代表正式验收' in text
