"""Archive integrity checks; media fixture flags are not codec validation."""
import json
from pathlib import Path

from PIL import Image
import pytest

from real_video_agent.download_support import digest, write_json
from real_video_agent.iteration_archive import fork_revision
from real_video_agent.minute_voice import resolve_prosody, synthesis_config, synthesis_identity


def read(path):return json.loads(Path(path).read_text('utf-8'))


def parent(root):
    for directory in ('flow','rendered','research/community','research/frames','acquisition/000','voice'):
        (root/directory).mkdir(parents=True,exist_ok=True)
    film=root/'rendered/one-minute-final.mp4';film.write_bytes(b'parent completed output fixture')
    write_json(root/'flow/state.json',dict(status='complete',pending=None,output=str(film)))
    write_json(root/'rendered/qa.json',dict(passed=True,sha256=digest(film)))
    media=root/'acquisition/000/source.mp4';media.write_bytes(b'hash-verified source media fixture')
    write_json(root/'acquisition/000/attempt.json',dict(status='downloaded_and_decode_verified',decode=dict(status='passed'),
               file=str(media),sha256=digest(media),route='yt-dlp',requested_url='https://example.org/original',artifacts=[]))
    Image.new('RGB',(600,300),'white').save(root/'research/community/post.png')
    Image.new('RGB',(640,360),'green').save(root/'research/frames/scene.png')
    write_json(root/'episode.json',dict(keywords='same controlled comparison',duration=60))
    write_json(root/'brief.json',dict(topic_id='test',beats=[]))
    write_json(root/'script.json',dict(clauses=['Read this.']))
    write_json(root/'shot-bank.json',dict(assets={'a':'acquisition/000/attempt.json'},scenes=[dict(asset='a',source_sha256=digest(media),
               frame_evidence=[str(root/'research/frames/scene.png')])]))
    write_json(root/'research/evidence.json',dict(sources=[dict(id='post',url='https://example.org/original',
               capture=dict(path=str(root/'research/community/post.png'),sha256=digest(root/'research/community/post.png')))]))
    (root/'voice/000.mp3').write_bytes(b'cached audio fixture');(root/'voice/000.wav').write_bytes(b'cached decoder output fixture')
    write_json(root/'voice/000.json',dict(identity='unchanged voice synthesis',sha256=digest(root/'voice/000.mp3')))
    for name in ('narration.wav','narration-raw.wav','timing.json'):(root/'voice'/name).write_text('must not be inherited')
    for name in ('preflight-private.json','credentials.json','cookies.json','capture.txt'):
        (root/'research'/name).write_text('private fixture, not real credentials')
    return root


def snapshot(root):return {str(p.relative_to(root)):digest(p) for p in root.rglob('*') if p.is_file()}


def test_fork_is_independent_hash_checked_and_does_not_inherit_completed_output(tmp_path):
    source=parent(tmp_path/'parent');before=snapshot(source);dest=tmp_path/'next'
    result=fork_revision(source,dest,1,['Let the scene breathe'])
    assert result['root']==str(dest) and result['revision']['status']=='inputs_ready'
    assert snapshot(source)==before
    assert not (dest/'rendered').exists() and not (dest/'flow').exists()
    assert not (dest/'voice/timing.json').exists() and not (dest/'voice/narration.wav').exists()
    assert {p.name for p in (dest/'voice').iterdir()}=={'000.mp3','000.wav','000.json'}
    assert not any((dest/'research'/name).exists() for name in ('preflight-private.json','credentials.json','cookies.json','capture.txt'))
    new=read(dest/'acquisition/000/attempt.json')
    assert new['file']==str(dest/'acquisition/000/source.mp4')
    assert digest(new['file'])==read(source/'acquisition/000/attempt.json')['sha256']
    assert new['reuse_verified_file'] is True and new['route']=='verified-reuse'
    assert new['reuse_validation']['decode_repeated'] is False
    assert new['reuse_from']['project']==str(source)
    bank=read(dest/'shot-bank.json')
    assert bank['scenes'][0]['frame_evidence']==[str(dest/'research/frames/scene.png')]
    evidence=read(dest/'research/evidence.json')
    assert evidence['sources'][0]['capture']['path']==str(dest/'research/community/post.png')
    assert result['revision']['download_performed'] is False
    (dest/'brief.json').write_text('next iteration changed')
    assert snapshot(source)==before


def test_fork_normalizes_inspection_asset_list_without_changing_parent(tmp_path):
    source=parent(tmp_path/'parent');bank=read(source/'shot-bank.json')
    bank['assets']=[{'source_id':key,'record':value} for key,value in bank['assets'].items()]
    write_json(source/'shot-bank.json',bank);before=snapshot(source)
    result=fork_revision(source,tmp_path/'next',1,['Keep the current story'])
    assert result['revision']['download_performed'] is False
    assert snapshot(source)==before


@pytest.mark.parametrize('change', ['state','qa','film','media','record_hash','capture','scene_hash','frame'])
def test_invalid_parent_is_rejected_before_destination_creation(tmp_path,change):
    source=parent(tmp_path/'parent');dest=tmp_path/'next'
    if change=='state':write_json(source/'flow/state.json',dict(status='awaiting_agent_tools',pending={}))
    elif change=='qa':write_json(source/'rendered/qa.json',dict(passed=False,sha256=digest(source/'rendered/one-minute-final.mp4')))
    elif change=='film':(source/'rendered/one-minute-final.mp4').write_bytes(b'changed after QA')
    elif change=='media':(source/'acquisition/000/source.mp4').write_bytes(b'changed source')
    elif change=='record_hash':
        p=source/'acquisition/000/attempt.json';data=read(p);data.pop('sha256');write_json(p,data)
    elif change=='capture':(source/'research/community/post.png').write_bytes(b'changed screenshot')
    elif change=='scene_hash':
        p=source/'shot-bank.json';data=read(p);data['scenes'][0]['source_sha256']='wrong';write_json(p,data)
    else:(source/'research/frames/scene.png').unlink()
    with pytest.raises(ValueError):fork_revision(source,dest,1,['Improve'])
    assert not dest.exists()


def test_missing_or_external_media_never_gets_copied(tmp_path):
    source=parent(tmp_path/'parent');p=source/'acquisition/000/attempt.json'
    outside=tmp_path/'outside.mp4';outside.write_bytes(b'outside fixture')
    data=read(p);data.update(file=str(outside),sha256=digest(outside));write_json(p,data)
    with pytest.raises(ValueError,match='outside'):fork_revision(source,tmp_path/'next',1,['Improve'])


def test_existing_or_nested_destination_is_not_overwritten(tmp_path):
    source=parent(tmp_path/'parent');dest=tmp_path/'next';dest.mkdir();(dest/'keep.txt').write_text('keep')
    with pytest.raises(ValueError,match='exists'):fork_revision(source,dest,1,['Improve'])
    assert (dest/'keep.txt').read_text()=='keep'
    with pytest.raises(ValueError,match='nested'):fork_revision(source,source/'child',1,['Improve'])


def test_changed_cached_audio_is_skipped_not_given_a_trusted_identity(tmp_path):
    source=parent(tmp_path/'parent');(source/'voice/000.mp3').write_bytes(b'changed cache')
    result=fork_revision(source,tmp_path/'next',2,['Improve'])
    assert result['revision']['voice_cache']==[]
    assert not (tmp_path/'next/voice/000.mp3').exists()


def fish_parent(root):
    source=parent(root)
    script=dict(voice_provider='fish',fish_model='s2.1-pro-free',fish_voice_id='1'*32,
                clauses=['看这个。'],prosody=['hook'])
    write_json(source/'script.json',script)
    config=synthesis_config(script,script['clauses'][0],resolve_prosody(script)[0])
    audio=source/'voice/000-fish.wav';audio.write_bytes(b'fish cache fixture')
    boundaries=[dict(type='WordBoundary',text='看这个',char_start=0,char_end=3,offset=800000,duration=8000000)]
    cache=dict(identity=synthesis_identity(config),config=config,sha256=digest(audio),
               boundaries=boundaries,boundaries_sha256=synthesis_identity(boundaries))
    write_json(source/'voice/000.json',cache)
    return source,cache


def test_fork_reuses_only_the_verified_fish_audio_and_boundaries(tmp_path):
    source,cache=fish_parent(tmp_path/'parent');dest=tmp_path/'next'
    cache['local_private_diagnostic']='private fixture'
    write_json(source/'voice/000.json',cache)
    snapshots=source/'research/fish-sse';snapshots.mkdir()
    (snapshots/'01.sse').write_bytes(b'raw service stream')
    write_json(snapshots/'alignment.json',dict(private='provider probe'))
    raw=source/'voice/clone-reference.wav';raw.write_bytes(b'raw clone input fixture')
    revision=fork_revision(source,dest,1,['Improve'])['revision']
    assert {p.name for p in (dest/'voice').iterdir()}=={'000-fish.wav','000.json'}
    assert digest(dest/'voice/000-fish.wav')==cache['sha256']
    assert revision['voice_cache']==[dict(index='000',identity=cache['identity'],sha256=cache['sha256'],
        provider='fish',model='s2.1-pro-free',boundaries_sha256=cache['boundaries_sha256'])]
    assert read(dest/'voice/000.json')=={k:v for k,v in cache.items() if k!='local_private_diagnostic'}
    assert not (dest/'research/fish-sse').exists()


@pytest.mark.parametrize('change',['audio','boundaries','identity','model','provider','voice','style','text'])
def test_fork_skips_fish_cache_with_mismatched_input_or_hash(tmp_path,change):
    source,cache=fish_parent(tmp_path/'parent');dest=tmp_path/'next'
    if change=='audio':
        (source/'voice/000-fish.wav').write_bytes(b'changed audio')
    elif change=='boundaries':
        cache['boundaries'][0]['offset']+=10
    elif change=='identity':
        cache['identity']='bad identity'
    else:
        field,value={'model':('model','s2.1-pro'),'provider':('provider','edge-tts'),
                     'voice':('voice','2'*32),'style':('style','curious'),'text':('text','新文本。')}[change]
        cache['config'][field]=value
        cache['identity']=synthesis_identity(cache['config'])
    write_json(source/'voice/000.json',cache)
    revision=fork_revision(source,dest,1,['Improve'])['revision']
    assert revision['voice_cache']==[]
    assert not (dest/'voice').exists()
