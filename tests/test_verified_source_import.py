import json
from pathlib import Path
import shutil
import subprocess

import pytest

from real_video_agent import automation as a, autopilot
from real_video_agent.verified_source_import import import_verified_source

URL = 'https://www.youtube.com/watch?v=fixture-public-source'


@pytest.fixture
def source(tmp_path):
    tools = {name:shutil.which(name) for name in ('ffmpeg','ffprobe')}
    if not all(tools.values()): pytest.skip('FFmpeg/FFprobe needed for verified source fixture')
    origin=tmp_path/'original';origin.mkdir();media=origin/'source.mp4'
    subprocess.run([tools['ffmpeg'],'-nostdin','-v','error','-f','lavfi','-i',
        'testsrc2=size=160x90:rate=5','-t','1','-c:v','libx264',str(media)],check=True,capture_output=True)
    probe=json.loads(subprocess.run([tools['ffprobe'],'-v','error','-show_streams','-show_format',
        '-of','json',str(media)],check=True,capture_output=True,text=True,encoding='utf-8').stdout)
    decoded=subprocess.run([tools['ffmpeg'],'-nostdin','-v','error','-xerror','-i',str(media),
        '-map','0:v','-map','0:a?','-f','null','-'],check=True,capture_output=True)
    (origin/'decode.log').write_bytes(decoded.stdout+decoded.stderr)
    a.write(origin/'probe.json',probe);a.write(origin/'source.info.json',{'id':'fixture-public-source','webpage_url':URL})
    record={'schema':'source-acquisition/v2','status':'downloaded_and_decode_verified','route':'yt-dlp',
        'requested_url':URL,'page_url':'https://example.com/observed-original','file':str(media),
        'sha256':a.sha(media),'size_bytes':media.stat().st_size,'duration_seconds':float(probe['format']['duration']),
        'video_streams':[{k:s.get(k) for k in ('codec_name','width','height')} for s in probe['streams'] if s['codec_type']=='video'],
        'decode':{'status':'passed','returncode':0,'all_video_audio_streams':True,'log':'decode.log'},
        'semantic_review':'not_performed','reuse_permission':'not_determined',
        'preflight':{'id':'fixture-public-source'},'extracted_metadata':{'id':'fixture-public-source'}}
    a.write(origin/'attempt.json',record)
    project=tmp_path/'project';project.mkdir()
    return origin,project,record


def test_verified_import_copies_evidence_and_is_inventory_compatible(source,monkeypatch):
    origin,project,record=source
    original={p.name:a.sha(p) for p in origin.iterdir()}
    target=project/'acquisition-import-canonical'
    result=import_verified_source(origin/'attempt.json',target,URL,record['sha256'])
    assert result['route']=='verified_local_import' and result['network_download_performed'] is False
    assert result['decode']['verification_origin']=='original_download_record_not_redecoded'
    assert result['semantic_review']=='not_performed' and result['reuse_permission']=='not_determined'
    assert (target/'origin-attempt.json').read_bytes()==(origin/'attempt.json').read_bytes()
    assert result['origin_attempt']['sha256']==original['attempt.json']
    assert all(a.sha(origin/name)==sha for name,sha in original.items())
    assert all(a.sha(target/name)==sha for name,sha in result['import_evidence_sha256'].items())
    a.write(project/'research/selection.json',{'selected':{'source_ids':['official']}})
    monkeypatch.setattr(autopilot.episode,'evidence_map',lambda root:{'official':{'video_url':URL,'expected_media_id':'fixture-public-source'}})
    inventory=autopilot.inventory(project)
    assert len(inventory)==1 and inventory[0]['source_id']=='official'
    assert Path(inventory[0]['record']).as_posix()=='acquisition-import-canonical/attempt.json'
    assert Path(inventory[0]['file']).is_relative_to(project)
    with pytest.raises(FileExistsError):
        import_verified_source(origin/'attempt.json',target,URL,record['sha256'])
    assert a.read(target/'attempt.json')==result


@pytest.mark.parametrize('change', ['media','url','sha','decode','probe'])
def test_import_rejects_changed_or_unverified_source_before_creating_target(source,change):
    origin,project,record=source;url=URL;sha=record['sha256']
    if change=='media': (origin/'source.mp4').write_bytes(b'error webpage')
    if change=='url': url='https://www.youtube.com/watch?v=other'
    if change=='sha': sha='b'*64
    if change=='decode':
        record['decode']['status']='failed';a.write(origin/'attempt.json',record)
    if change=='probe':
        probe=a.read(origin/'probe.json');probe['streams'][0]['width']=999;a.write(origin/'probe.json',probe)
    target=project/'acquisition-import-invalid'
    with pytest.raises(ValueError): import_verified_source(origin/'attempt.json',target,url,sha)
    assert not target.exists()


def test_import_rejects_junction_in_source_or_target_parent(source,monkeypatch):
    origin,project,record=source
    if not hasattr(Path,'is_junction'): pytest.skip('Junction API is Windows-specific')
    old=Path.is_junction
    monkeypatch.setattr(Path,'is_junction',lambda path:path==origin or old(path))
    with pytest.raises(ValueError,match='junctions'):
        import_verified_source(origin/'attempt.json',project/'acquisition-import-new',URL,record['sha256'])
