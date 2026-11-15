"""Import an existing verified download without pretending to download it again."""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import shutil
import tempfile

from .download_support import digest, media_identity_matches, write_json


def _plain_path(value):
    path = Path(value).expanduser().absolute()
    if '..' in path.parts:
        raise ValueError('Import paths cannot contain traversal')
    for item in [path, *path.parents]:
        if item.is_symlink() or (hasattr(item, 'is_junction') and item.is_junction()):
            raise ValueError('Import paths cannot contain symlinks or junctions')
    return path.resolve()


def _read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def import_verified_source(source_attempt, target_dir, expected_url, expected_sha256):
    source_attempt = _plain_path(source_attempt); target = _plain_path(target_dir)
    if target.exists():
        raise FileExistsError('Import target already exists; never overwrite an acquisition')
    if not target.name.startswith('acquisition-import-') or not target.parent.is_dir():
        raise ValueError('Use a fresh acquisition-import-* directory under an existing project directory')
    if not isinstance(expected_url,str) or not expected_url.startswith(('https://','http://')):
        raise ValueError('Expected original URL is required')
    if not isinstance(expected_sha256,str) or not re.fullmatch('[a-f0-9]{64}',expected_sha256):
        raise ValueError('Expected media SHA-256 is required')
    if source_attempt.name != 'attempt.json' or not source_attempt.is_file():
        raise ValueError('Import requires an existing attempt.json')
    origin = source_attempt.parent
    if target.is_relative_to(origin):
        raise ValueError('Import destination must be outside the original acquisition')
    record_sha = digest(source_attempt); record = _read(source_attempt)
    if record.get('status') != 'downloaded_and_decode_verified' or record.get('requested_url') != expected_url:
        raise ValueError('Source status or original URL does not match the requested verified download')
    if record.get('sha256') != expected_sha256 or not media_identity_matches(record,record.get('expected_media_id')):
        raise ValueError('Source media hash or identity does not match')
    decode = record.get('decode',{})
    if (decode.get('status') != 'passed' or type(decode.get('returncode')) is not int
            or decode['returncode'] != 0 or decode.get('all_video_audio_streams') is not True):
        raise ValueError('Source lacks a successful complete video/audio decode record')
    media = Path(record.get('file',''))
    media = _plain_path(media if media.is_absolute() else origin/media)
    if not media.is_relative_to(origin) or not media.is_file():
        raise ValueError('Original media must be a regular file within its acquisition directory')
    if media.name in ('attempt.json','origin-attempt.json','probe.json','decode.log') or media.stat().st_size <= 0:
        raise ValueError('Original media filename or size is invalid')
    if media.stat().st_size != record.get('size_bytes') or digest(media) != expected_sha256:
        raise ValueError('Source file size or hash changed')
    probe_path = _plain_path(origin/'probe.json')
    decode_path = _plain_path(origin/str(decode.get('log','')))
    if not decode_path.is_relative_to(origin) or not decode_path.is_file() or decode_path.stat().st_size > 1024:
        raise ValueError('Decode log is missing or inconsistent with a clean decode')
    if decode_path.read_text(encoding='utf-8-sig').strip():
        raise ValueError('Decode log contains errors; verified status is inconsistent')
    hashes = {'origin-attempt.json':record_sha, 'probe.json':digest(probe_path), 'decode.log':digest(decode_path)}
    probe = _read(probe_path)
    streams = [stream for stream in probe.get('streams',[]) if stream.get('codec_type') == 'video'
               and not stream.get('disposition',{}).get('attached_pic')]
    video = [{key:stream.get(key) for key in ('codec_name','width','height')} for stream in streams]
    duration = float(probe.get('format',{}).get('duration',0))
    if (not video or any(not isinstance(row.get('width'),int) or not isinstance(row.get('height'),int)
                         or row['width'] <= 0 or row['height'] <= 0 for row in video)
            or video != record.get('video_streams') or not math.isfinite(duration) or duration <= 0
            or abs(duration-float(record.get('duration_seconds',0))) > .01
            or int(probe.get('format',{}).get('size',-1)) != record['size_bytes']):
        raise ValueError('Video stream, duration or size does not match the verified probe record')
    files = {'origin-attempt.json':source_attempt,'probe.json':probe_path,'decode.log':decode_path,
             media.name:media}
    hashes[media.name] = expected_sha256
    info = _plain_path(media.with_suffix('.info.json'))
    if info.exists():
        files[info.name] = info; hashes[info.name] = digest(info)
    temporary = Path(tempfile.mkdtemp(prefix=f'.{target.name}-',dir=target.parent))
    try:
        for name, original in files.items():
            if name == 'attempt.json' or Path(name).name != name:
                raise ValueError('Unsafe source filename')
            shutil.copy2(original,temporary/name)
            if digest(temporary/name) != hashes[name] or digest(original) != hashes[name]:
                raise ValueError('Source or copied evidence changed during import')
        copied = dict(record)
        copied.update(route='verified_local_import', acquisition_method='verified_local_import',
            network_download_performed=False, imported_utc=datetime.now(timezone.utc).isoformat(),
            file=str(target/media.name),
            artifacts=[{'file':str(target/media.name),'size_bytes':record['size_bytes'],'sha256':expected_sha256}],
            decode={**decode,'log':'decode.log','verification_origin':'original_download_record_not_redecoded'},
            origin_attempt={'path':str(source_attempt),'sha256':record_sha,'original_url':expected_url,
                            'media_sha256':expected_sha256,'route':record.get('route'),
                            'record_copy':'origin-attempt.json'},
            import_evidence_sha256=hashes)
        write_json(temporary/'attempt.json',copied)
        # A directory rename exposes the complete verified import at once; no
        # preexisting destination is removed or merged.
        if target.exists(): raise FileExistsError('Import target appeared concurrently')
        temporary.rename(target)
        return copied
    finally:
        # Delete only our verified, private staging directory on failure.
        if temporary.exists() and temporary.resolve().parent == target.parent and temporary.name.startswith(f'.{target.name}-'):
            shutil.rmtree(temporary)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source_attempt');parser.add_argument('target_dir')
    parser.add_argument('--expected-url',required=True);parser.add_argument('--expected-sha256',required=True)
    args=parser.parse_args(argv)
    value=import_verified_source(args.source_attempt,args.target_dir,args.expected_url,args.expected_sha256)
    print(json.dumps({'route':value['route'],'file':value['file'],'sha256':value['sha256'],
                      'network_download_performed':False},ensure_ascii=False))


if __name__=='__main__':main()
