"""Fork verified episode inputs without rewriting or copying a prior render.

This is an input archive operation, not a new download or a completed workflow.
The host must create a fresh flow and run/review the resulting episode.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil

from .download_support import digest, write_json
from .episode import asset_record_mapping


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def _inside(root, value):
    path=Path(value)
    if not path.is_absolute():path=root/path
    if path.is_symlink():raise ValueError('Symlink revision input is not accepted')
    path=path.resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError('Revision input missing or outside source project')
    return path


def _public(relative):
    name=relative.name.lower()
    if any(re.search(r'private|cookie|credential|secret|token',part,re.I) for part in relative.parts):return False
    if name.startswith(('.env','preflight')) or name.endswith('.info.json'):return False
    if name in ('matching.json','gaps.json','acquisition-status.json','test-results.json'):return False
    if re.match(r'(?:job-\d+|auto-manifest-)',name):return False
    if 'motion-repro' in relative.parts:return False
    if {'fish-sse','probe-boundaries','voice-clone-fish-preview'} & set(relative.parts):return False
    return relative.suffix.lower() in ('.json','.png','.jpg','.jpeg','.webp')


def _rewrite(value,source,dest):
    if isinstance(value,dict):return {k:_rewrite(v,source,dest) for k,v in value.items()}
    if isinstance(value,list):return [_rewrite(v,source,dest) for v in value]
    if isinstance(value,str):
        # Only entire absolute filesystem paths change. URLs and prose remain
        # original evidence, and relative project paths already work in a fork.
        p=Path(value)
        if p.is_absolute():p=p.resolve()
        if p.is_absolute() and p.is_relative_to(source):return str(dest/p.relative_to(source))
    return value


def _fish_cache_configs(script):
    from .minute_voice import resolve_prosody, synthesis_config

    try:
        return {f'{index:03}':synthesis_config(script,text,delivery)
                for index,(text,delivery) in enumerate(zip(script['clauses'],resolve_prosody(script)))}
    except (KeyError,TypeError,ValueError):
        return {}


def fork_revision(source,dest,round_number,objectives):
    """Copy public inputs, hash-verified assets and matching sentence caches.

    Destination must not exist and must not contain/be contained by the source.
    All prerequisites are validated before creating it. A copy error leaves an
    explicit ``copying`` revision, never a completed flow or fake render.
    """
    source=Path(source).resolve();dest=Path(dest).resolve()
    if not source.is_dir():raise ValueError('Source project does not exist')
    if dest.exists():raise ValueError('Destination exists; previous iterations are immutable')
    if dest.is_relative_to(source) or source.is_relative_to(dest):raise ValueError('Revision projects must not be nested')
    if isinstance(round_number,bool) or not isinstance(round_number,int) or round_number<1:
        raise ValueError('Round number must be a positive integer')
    if not isinstance(objectives,list) or not objectives or any(not isinstance(x,str) or not x.strip() for x in objectives):
        raise ValueError('Revision needs explicit nonempty objectives')
    state=read(source/'flow/state.json');qa=read(source/'rendered/qa.json')
    film=_inside(source,'rendered/one-minute-final.mp4')
    if state.get('status')!='complete' or state.get('pending') is not None or qa.get('passed') is not True:
        raise ValueError('Parent workflow and QA must be complete before revision')
    film_sha=digest(film)
    if not qa.get('sha256') or qa['sha256']!=film_sha:raise ValueError('Parent output hash differs from completed QA')
    if state.get('output') and Path(state['output']).resolve()!=film:raise ValueError('Parent workflow points at a different output')
    bank=read(source/'shot-bank.json')
    bank['assets']=asset_record_mapping(bank.get('assets'))
    if not bank['assets']:raise ValueError('Parent shot bank has no verified assets')

    files={};asset_records={};assets=[];cache_entries=[];fish_records={};fish_audio_hashes={}
    def include(path):
        p=_inside(source,path);relative=p.relative_to(source)
        if p.is_symlink():raise ValueError('Symlink revision input is not accepted')
        files[relative]=p
        return relative
    for name in ('episode.json','brief.json','shot-bank.json','research/evidence.json'):
        include(name)
    script={}
    if (source/'script.json').is_file():
        include('script.json');script=read(source/'script.json')
    for path in (source/'research').rglob('*'):
        if path.is_file() and _public(path.relative_to(source)):include(path)
    for scene in bank.get('scenes',[]):
        for frame in scene.get('frame_evidence',[]):
            relative=include(frame)
            if not _public(relative):raise ValueError('Frame evidence must be a public image input')
    for row in read(source/'research/evidence.json').get('sources',[]):
        capture=row.get('capture')
        if capture:
            image=_inside(source,capture['path'])
            if not capture.get('sha256') or digest(image)!=capture['sha256']:raise ValueError('Parent screenshot hash differs from evidence')
            relative=include(image)
            if not _public(relative):raise ValueError('Capture must be a public image input')
    for key,relative in bank['assets'].items():
        record_path=_inside(source,relative);record=read(record_path)
        if record.get('status')!='downloaded_and_decode_verified' or record.get('decode',{}).get('status')!='passed':
            raise ValueError('Revision assets require successful download and decode records')
        media=_inside(source,record.get('file',''))
        if not record.get('sha256') or digest(media)!=record['sha256']:raise ValueError('Parent source hash differs from download record')
        media_rel=include(media);record_rel=include(record_path)
        for scene in bank.get('scenes',[]):
            if scene.get('asset')==key and scene.get('source_sha256')!=record['sha256']:
                raise ValueError('Parent scene review is not bound to source bytes')
        asset_records[record_rel]=record
        assets.append(dict(asset=key,record=str(record_rel),file=str(media_rel),sha256=record['sha256'],
                           parent_record_sha256=digest(record_path)))
    fish=isinstance(script,dict) and script.get('voice_provider')=='fish'
    if fish:
        from .minute_voice import synthesis_identity

        expected_configs=_fish_cache_configs(script)
    for record_path in sorted((source/'voice').glob('*.json')):
        if not re.fullmatch(r'\d+\.json',record_path.name):continue
        cached=read(_inside(source,record_path))
        if not isinstance(cached,dict):continue
        if fish:
            config=expected_configs.get(record_path.stem)
            boundaries=cached.get('boundaries')
            if (config is None or cached.get('config')!=config or cached.get('identity')!=synthesis_identity(config)
                    or not isinstance(boundaries,list) or not boundaries
                    or cached.get('boundaries_sha256')!=synthesis_identity(boundaries)):
                continue
            audio=record_path.with_name(f'{record_path.stem}-fish.wav')
            if not audio.is_file() or digest(_inside(source,audio))!=cached.get('sha256'):continue
            relative=include(record_path);audio_relative=include(audio)
            fish_records[relative]={key:cached[key] for key in ('identity','config','sha256','boundaries','boundaries_sha256')}
            fish_audio_hashes[audio_relative]=cached['sha256']
            cache_entries.append(dict(index=record_path.stem,identity=cached['identity'],sha256=cached['sha256'],
                                      provider=config['provider'],model=config['model'],boundaries_sha256=cached['boundaries_sha256']))
            continue
        if isinstance(cached.get('config'),dict) and cached['config'].get('provider')=='fish':continue
        mp3=record_path.with_suffix('.mp3')
        if not cached.get('identity') or not cached.get('sha256') or not mp3.is_file() or digest(mp3)!=cached['sha256']:continue
        include(record_path);include(mp3)
        wav=record_path.with_suffix('.wav')
        if wav.is_file():include(wav)
        cache_entries.append(dict(index=record_path.stem,identity=cached['identity'],sha256=cached['sha256']))

    hashes={str(relative):digest(path) for relative,path in files.items()}
    record=dict(schema='episode-revision/v1',status='copying',round=round_number,objectives=objectives,
                created_at=datetime.now(timezone.utc).isoformat(),parent_project=str(source),
                parent_output_sha256=film_sha,parent_qa_sha256=digest(source/'rendered/qa.json'),
                assets=assets,voice_cache=cache_entries,download_performed=False,
                parent_decode_reused=True,source_hashes_rechecked=True,
                note='Verified byte reuse, not a new download or a new visual/listening review. Start and review a fresh workflow.')
    dest.mkdir(parents=True,exist_ok=False);write_json(dest/'revision.json',record)
    for relative,path in files.items():
        target=dest/relative;target.parent.mkdir(parents=True,exist_ok=True)
        if relative in fish_records:
            write_json(target,fish_records[relative])
        elif path.suffix.lower()=='.json':
            data=_rewrite(read(path),source,dest)
            if relative in asset_records:
                original=asset_records[relative]
                data.update(route='verified-reuse',parent_route=original.get('route'),reuse_verified_file=True,
                            reuse_from=dict(project=str(source),record=str(relative),record_sha256=hashes[str(relative)]),
                            reuse_validation=dict(sha256_verified=True,decode_repeated=False))
                data['artifacts']=[dict(file=data['file'],size_bytes=_inside(source,original['file']).stat().st_size,sha256=data['sha256'])]
            write_json(target,data)
        else:
            shutil.copy2(path,target)
            if digest(target)!=fish_audio_hashes.get(relative,hashes[str(relative)]):
                raise ValueError('Copied revision input hash changed')
    record.update(status='inputs_ready',copied_files=len(files),input_sha256={str(r):digest(dest/r) for r in files})
    write_json(dest/'revision.json',record)
    return dict(root=str(dest),revision=record)
