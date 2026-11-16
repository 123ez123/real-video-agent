"""Synthetic dual reviews and silent WAV are test fixtures, never real approvals."""
import wave
import pytest
from real_video_agent import audio_workflow as a,briefing_workflow as b,briefing_film as f
from real_video_agent.download_support import write_json,digest
from test_briefing_workflow import approved_fixture

@pytest.fixture
def audio(tmp_path):
    source=approved_fixture(tmp_path/'script');root=tmp_path/'audio';b.prepare_audio(source,root)
    script=a.read(root/'script.json');(root/'voice').mkdir();count=len(script['clauses'])
    with wave.open(str(root/'voice/narration.wav'),'wb') as out:
        out.setnchannels(1);out.setsampwidth(2);out.setframerate(8000);out.writeframes(b'\0\0'*8000*count)
    clauses=[dict(text=text,raw_start=i,raw_end=i+1,words=[dict(text=text,char_start=0,char_end=len(text),raw_start=i,raw_end=i+1)]) for i,text in enumerate(script['clauses'])]
    write_json(root/'voice/timing.json',dict(sha256=digest(root/'voice/narration.wav'),tempo_ratio=1,clauses=clauses))
    return root


def test_private_transfer_does_not_forge_listening_or_modify_source(audio,tmp_path):
    before={str(p.relative_to(audio)):digest(p) for p in audio.rglob('*') if p.is_file()}
    dest=tmp_path/'video';result=a.prepare_video_draft(audio,dest,production_authorization='Create a private draft directly; I will view the video.')
    assert result['actual_listening_verified'] is False and result['user_audio_acceptance'] is False
    assert not (dest/'research/audio-review.json').exists()
    assert not (dest/'research/promotion.json').exists() and not (dest/'flow').exists()
    a.validate_production_authorization(dest)
    assert before=={str(p.relative_to(audio)):digest(p) for p in audio.rglob('*') if p.is_file()}
    assert (dest/'voice/narration.wav').read_bytes()==(audio/'voice/narration.wav').read_bytes()

@pytest.mark.parametrize('case',['wrong_scope','missing','stale','false_acceptance'])
def test_private_authorization_invalid_cases(audio,tmp_path,case):
    dest=tmp_path/'video';a.prepare_video_draft(audio,dest,production_authorization='Private video draft')
    path=dest/'research/production-authorization.json';auth=a.read(path)
    if case=='missing':path.unlink()
    elif case=='stale':(dest/'research/fact-check.md').write_text('changed')
    else:
        if case=='wrong_scope':auth['scope']='publish'
        else:auth['user_audio_acceptance']=True
        write_json(path,auth)
    with pytest.raises((ValueError,FileNotFoundError)):a.validate_production_authorization(dest)


def test_missing_independent_review_blocks(audio,tmp_path):
    (audio/'research/writing-review-cold.json').unlink()
    with pytest.raises((ValueError,FileNotFoundError)):a.prepare_video_draft(audio,tmp_path/'video',production_authorization='Private draft')
    assert not (tmp_path/'video').exists()


def test_film_requires_explicit_private_mode_and_default_stays_strict(audio,tmp_path):
    dest=tmp_path/'video';a.prepare_video_draft(audio,dest,production_authorization='Private video draft')
    beats=a.read(dest/'brief.json')['beats'];ids={sid for beat in beats for sid in beat['source_ids']}
    sources={sid:dict(url=f'https://example.org/{sid}',title='fixture',author='fixture',published_at='2026-11-16',rights_note='test only') for sid in ids}
    plan=dict(scope='private-source-news-film',edition='test',sources=sources,shots=[dict(beat_index=i,start=i,end=i+1,kind='editorial',source_id=beat['source_ids'][0],label='中文摘要',headline='测试',summary='夹具') for i,beat in enumerate(beats)])
    write_json(dest/'research/film-plan.json',plan)
    with pytest.raises((ValueError,FileNotFoundError)):f.validate(dest)
    plan['authorization_mode']='private-draft-render';write_json(dest/'research/film-plan.json',plan)
    with pytest.raises(ValueError,match='continuous motion'):f.validate(dest)
    plan['dynamic_policy']={'max_static_ratio':.2}
    plan['continuous_motion_policy']={'scope':'continuous-narrative-motion','independent_visual_review':'required','style_status':'existing_confirmed','style_confirmation_note':'Synthetic test fixture only'}
    for shot in plan['shots']:shot.update(kind='motion_graphic',label='原创机制示意',motion={'mechanism':'sequence'},motion_observation='Synthetic stage progression')
    write_json(dest/'research/film-plan.json',plan);f.validate(dest)
    plan['authorization_mode']='publish';write_json(dest/'research/film-plan.json',plan)
    with pytest.raises(ValueError,match='authorization mode'):f.validate(dest)


def test_empty_authorization_rejected_before_work(audio,tmp_path):
    with pytest.raises(ValueError,match='authorization'):a.prepare_video_draft(audio,tmp_path/'video',production_authorization='')


def test_change_during_copy_cannot_create_authorization(audio,tmp_path,monkeypatch):
    original=a.shutil.copy2
    changed=False
    def mutate(source,dest,*args,**kwargs):
        nonlocal changed
        result=original(source,dest,*args,**kwargs)
        if not changed:
            changed=True;(audio/'research/fact-check.md').write_text('concurrent mutation')
        return result
    monkeypatch.setattr(a.shutil,'copy2',mutate)
    dest=tmp_path/'video'
    with pytest.raises(ValueError,match='changed during copy'):a.prepare_video_draft(audio,dest,production_authorization='Private draft')
    assert not (dest/'research/production-authorization.json').exists()


def test_authorization_change_during_validation_is_rejected(audio,tmp_path,monkeypatch):
    dest=tmp_path/'video';a.prepare_video_draft(audio,dest,production_authorization='Private draft')
    original=a._draft_audio
    def mutate(root):
        result=original(root);path=root/'research/production-authorization.json'
        auth=a.read(path);auth['production_authorization']='changed concurrently';write_json(path,auth)
        return result
    monkeypatch.setattr(a,'_draft_audio',mutate)
    with pytest.raises(ValueError,match='authorization changed'):a.validate_production_authorization(dest)
