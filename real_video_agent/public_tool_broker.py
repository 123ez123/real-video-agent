"""Finite public-page/local-media broker for registered jobs; no shell or credentials.

The model writes a request inside its project. A separately started trusted process
executes only this fixed tool and publishes a hash-bound receipt. It never advances
the editorial controller or answers a human decision.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import shutil
import socket
import time
import urllib.request
from urllib.parse import urlsplit, unquote

from . import automation as a
from . import aihot_source, public_capture

MEDIA_FORMATS = 'mov,matroska,webm,avi'


def _media_input(project, request):
    keys = {'action','media_path','expected_sha256','output'}
    if request.get('action') != 'transcribe_media': keys.add('timestamps')
    if set(request) != keys:
        raise ValueError('Local media tool request contains missing or unsupported fields')
    if not isinstance(request['media_path'], str) or not isinstance(request['expected_sha256'], str) or not re.fullmatch(r'[a-f0-9]{64}',request['expected_sha256']):
        raise ValueError('Media input requires a relative path and exact SHA-256')
    stamps = request.get('timestamps',[0])
    if (not isinstance(stamps, list) or not 1 <= len(stamps) <= 16
            or any(type(value) not in (int,float) or not math.isfinite(value) or not 0 <= value <= 7200 for value in stamps)
            or stamps != sorted(set(stamps))):
        raise ValueError('Media timestamps must be 1..16 unique increasing finite seconds within 0..7200')
    source = contained(project, request['media_path'])
    if not source.is_file() or source.suffix.lower() not in ('.mp4','.m4v','.mov','.mkv','.webm','.avi'):
        raise ValueError('Media input must be an existing project-local video container')
    if not 1 <= source.stat().st_size <= 4*1024**3:
        raise ValueError('Media input must be nonempty and at most 4 GiB')
    if a.sha(source) != request['expected_sha256']:
        raise ValueError('Media input hash differs from expected_sha256')
    return source


def transcribe_local_media(project, request, output, config):
    """Bounded CPU transcription subprocess; cache-only unless private config opts in."""
    from .source_transcript import MODEL_REPOSITORIES
    from .background_worker import _ProcessTree
    source = _media_input(project,request)
    output.mkdir(parents=True,exist_ok=False)
    report = {'schema':'broker-local-transcription/v1','status':'transcription_failed','success':False,
              'input_path':request['media_path'],'input_sha256':request['expected_sha256'],
              'captured_at':a.now(),'listening_reviewed':False,'audio_review_performed':False,
              'quotes_verified':False,'quote_review_required':True,
              'limits':{'duration_seconds':1800,'file_bytes':4*1024**3,'timeout_seconds':300}}
    deadline=time.monotonic()+300; tree=None
    try:
        settings=config.get('source_transcription',{})
        model=settings.get('model','tiny.en'); cache=settings.get('model_cache')
        allow=settings.get('allow_model_download',False); language=settings.get('language')
        if model not in MODEL_REPOSITORIES or not isinstance(allow,bool):
            raise ValueError('Private source_transcription configuration is invalid')
        if not isinstance(cache,str) or not Path(cache).is_absolute():
            raise ValueError('Configure a private absolute source_transcription.model_cache')
        if language is not None and (not isinstance(language,str) or not re.fullmatch(r'[a-z]{2,3}',language)):
            raise ValueError('Transcription language must be a configured ISO language code')
        probe=config.get('local_media_tools',{}).get('ffprobe','')
        if not Path(probe).is_absolute() or not Path(probe).is_file():
            raise FileNotFoundError('Runtime local_media_tools.ffprobe is required')
        checked=subprocess.run([probe,'-v','error','-protocol_whitelist','file','-format_whitelist',MEDIA_FORMATS,
            '-show_entries','format=duration:stream=codec_type','-of','json',str(source)],capture_output=True,
            text=True,encoding='utf-8',errors='replace',timeout=20,check=True,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        info=json.loads(checked.stdout);duration=float(info.get('format',{}).get('duration',0))
        if not math.isfinite(duration) or not 0 < duration <= 1800 or not any(s.get('codec_type')=='audio' for s in info.get('streams',[])):
            raise ValueError('Transcription requires an audio stream and measured duration within 1800 seconds')
        report.update(duration_seconds=duration,model=model,allow_model_download=allow)
        args=[sys.executable,'-X','utf8','-m','real_video_agent.source_transcript',str(source),
              '--sha256',request['expected_sha256'],'--output',str(output/'transcript-output'),
              '--model-cache',cache,'--model',model]
        if language: args.extend(['--language',language])
        if allow: args.append('--allow-model-download')
        env={**os.environ,'PYTHONUTF8':'1'}
        if not allow: env.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
        tree=_ProcessTree()
        with (output/'transcription.log').open('w',encoding='utf-8') as log:
            process=subprocess.Popen(args,stdout=log,stderr=log,env=env,cwd=Path(__file__).resolve().parents[1],
                creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0,start_new_session=os.name!='nt')
            tree.attach(process)
            exit_code=process.wait(timeout=max(.1,deadline-time.monotonic()))
        if exit_code:
            report['exit_code']=exit_code
            error=(output/'transcription.log').read_text(encoding='utf-8',errors='replace')[-600:]
            report.update(category='model_cache_missing' if 'cache' in error.lower() and not allow else 'transcription_execution',error=error)
        else:
            for name in ('transcript.json','transcript.txt'):
                original=contained(project,(output/'transcript-output'/name).relative_to(project))
                shutil.copy2(original,output/name)
            transcript=a.read(output/'transcript.json')
            if (transcript.get('source',{}).get('sha256') != request['expected_sha256']
                    or transcript.get('integrity',{}).get('source_unchanged') is not True
                    or transcript.get('integrity',{}).get('text_sha256') != a.sha(output/'transcript.txt')
                    or transcript.get('review') != {'listening_reviewed':False,'quotes_verified':False,'source_claims_approved':False}):
                raise ValueError('Transcription output source/review binding is invalid')
            _media_input(project,request)
            report.update(success=True,status='transcribed_pending_quote_review',transcript_file='transcript.json',
                          text_file='transcript.txt',transcript_sha256=a.sha(output/'transcript.json'),
                          text_sha256=a.sha(output/'transcript.txt'))
    except FileNotFoundError as exc:
        report.update(category='dependency',error=str(exc)[:400])
    except PermissionError as exc:
        report.update(category='execution_access_denied',error=str(exc)[:400])
    except subprocess.TimeoutExpired:
        report.update(category='transcription_timeout',error='Local CPU transcription exceeded its bounded deadline')
    except subprocess.CalledProcessError as exc:
        report.update(category='media_probe_error',exit_code=exc.returncode,error=(exc.stderr or '')[-600:])
    except (OSError,ValueError,KeyError,TypeError,RuntimeError) as exc:
        report.update(category='transcription_validation',error=f'{type(exc).__name__}: {str(exc)[:400]}')
    finally:
        if tree is not None: tree.close()
        a.write(output/'capture.json',report)
    return report


def inspect_media(project, request, output, config):
    """Fixed local-only frame inspection; never network, listening or approval."""
    from PIL import Image, ImageDraw
    source = _media_input(project, request)
    output.mkdir(parents=True, exist_ok=False)
    report = {'schema':'local-media-inspection/v1', 'success':False, 'status':'inspection_failed',
              'input_path':request['media_path'], 'input_sha256':request['expected_sha256'],
              'timestamps':request['timestamps'], 'frames':[], 'captured_at':a.now(),
              'audio_review_performed':False, 'network_access':False, 'visual_review_required':True,
              'limits':{'duration_seconds':7200,'frames':16,'frame_size':[640,360],'total_timeout_seconds':120}}
    deadline = time.monotonic()+120
    def run(args, timeout):
        remaining = deadline-time.monotonic()
        if remaining <= 0: raise subprocess.TimeoutExpired(args, 120)
        return subprocess.run(args, capture_output=True, text=True, encoding='utf-8',errors='replace',
                              timeout=min(timeout, remaining), check=True,
                              creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    try:
        tools = config.get('local_media_tools', {})
        for name in ('ffmpeg','ffprobe'):
            program = Path(tools.get(name, ''))
            if not program.is_absolute() or not program.is_file():
                raise FileNotFoundError(f'Runtime local_media_tools.{name} must name an installed absolute executable')
        info = json.loads(run([str(tools['ffprobe']),'-v','error','-protocol_whitelist','file',
            '-format_whitelist',MEDIA_FORMATS,'-select_streams','v:0','-show_entries',
            'format=duration,format_name:stream=codec_type,width,height','-of','json',str(source)],20).stdout)
        duration = float(info.get('format',{}).get('duration',0))
        streams = info.get('streams',[])
        if (not math.isfinite(duration) or not 0 < duration <= 7200 or not streams
                or streams[0].get('codec_type') != 'video'
                or not 0 < streams[0].get('width',0) <= 8192 or not 0 < streams[0].get('height',0) <= 8192):
            raise ValueError('Media duration or video dimensions exceed inspection bounds, or no video stream exists')
        if any(stamp >= duration for stamp in request['timestamps']):
            raise ValueError('Requested timestamp is outside the measured video duration')
        report.update(duration_seconds=duration, source_dimensions=[streams[0]['width'],streams[0]['height']],
                      format_name=info['format'].get('format_name'))
        for index,stamp in enumerate(request['timestamps'],1):
            target = output/f'frame-{index:03d}.png'
            run([str(tools['ffmpeg']),'-nostdin','-v','error','-protocol_whitelist','file',
                 '-format_whitelist',MEDIA_FORMATS,'-ss',str(stamp),'-i',str(source),'-map','0:v:0',
                 '-an','-sn','-dn','-frames:v','1','-vf',
                 'scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2,setsar=1',
                 '-threads','1',str(target)],15)
            with Image.open(target) as frame:
                if frame.format != 'PNG' or frame.size != (640,360):
                    raise ValueError('Extracted frame is invalid or exceeds dimensions')
                frame.verify()
            report['frames'].append({'file':target.name,'timestamp_seconds':stamp,'sha256':a.sha(target)})
        columns = min(4,len(report['frames'])); rows = math.ceil(len(report['frames'])/columns)
        sheet = Image.new('RGB',(columns*640,rows*384),'#111111'); draw = ImageDraw.Draw(sheet)
        for index,item in enumerate(report['frames']):
            x,y = (index%columns)*640,(index//columns)*384
            with Image.open(output/item['file']) as frame: sheet.paste(frame.convert('RGB'),(x,y))
            draw.text((x+8,y+364),f"Frame {index+1} | {item['timestamp_seconds']:.3f}s",fill='white')
        sheet.save(output/'contact.png'); sheet.close()
        _media_input(project,request)  # Reject input modified during inspection.
        report.update(success=True,status='inspected_pending_visual_review',screenshot='contact.png',
                      screenshot_sha256=a.sha(output/'contact.png'))
    except FileNotFoundError as exc:
        report.update(category='dependency',error=str(exc)[:400])
    except PermissionError as exc:
        report.update(category='execution_access_denied',error=str(exc)[:400])
    except subprocess.TimeoutExpired:
        report.update(category='inspection_timeout',error='Bounded local media inspection timed out')
    except subprocess.CalledProcessError as exc:
        report.update(category='media_decode_error',exit_code=exc.returncode,error=(exc.stderr or '')[-600:])
    except (OSError,ValueError,KeyError,TypeError) as exc:
        report.update(category='media_validation',error=f'{type(exc).__name__}: {str(exc)[:400]}')
    finally:
        a.write(output/'capture.json', report)
    return report


def _aihot_url(url):
    parsed = urlsplit(url)
    decoded = parsed.path
    for _ in range(3):
        decoded = unquote(decoded)
    if (parsed.hostname != 'aihot.news' or not decoded.startswith('/api/v1/agent/') or parsed.fragment
            or '\\' in decoded or any(part in ('.', '..') for part in decoded.split('/'))):
        raise ValueError('AIHOT fetch permits only https://aihot.news/api/v1/agent/*')
    try:
        public_capture.public_url(url)
    except socket.gaierror:
        # In a proxy-only runtime the HTTPS proxy resolves the pinned service host.
        # Never apply this exception to generic webpage capture or bypassed hosts.
        if not urllib.request.getproxies().get('https') or urllib.request.proxy_bypass('aihot.news'):
            raise
        public_capture.public_url(url, resolve=False)
    return url


class _AIHOTRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _aihot_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_aihot(url, output):
    _aihot_url(url)
    output.mkdir(parents=True, exist_ok=False)
    request = aihot_source.request_for(url)
    with urllib.request.build_opener(_AIHOTRedirect()).open(request, timeout=30) as response:
        _aihot_url(response.url)
        body = aihot_source.response_bytes(response, 2*1024*1024)
        content_type = response.headers.get_content_type()
        if content_type not in ('application/json', 'text/plain', 'text/markdown'):
            raise ValueError('AIHOT returned a non-data response')
        text = body.decode('utf-8-sig')
        if content_type == 'application/json':
            json.loads(text)
        if text.lstrip().lower().startswith(('<!doctype html', '<html')):
            raise ValueError('AIHOT returned an error webpage')
        (output/'response.txt').write_text(text, encoding='utf-8')
        report = {'success':True, 'status':'fetched_pending_source_review', 'requested_url':url,
                  'final_url':response.url, 'http_status':response.status, 'content_type':content_type,
                  'captured_at':a.now(), 'tls_verification':True, 'authenticated':False,
                  'text_file':'response.txt', 'text_sha256':a.sha(output/'response.txt')}
        a.write(output/'capture.json', report)
        return report


def contained(project, relative):
    """Reject every existing symlink/junction, not just lexical traversal."""
    path = Path(relative)
    if path.is_absolute() or '..' in path.parts:
        raise ValueError('Tool path must stay in its project')
    current = project
    for part in path.parts:
        current = current / part
        if current.is_symlink() or (hasattr(current, 'is_junction') and current.is_junction()):
            raise ValueError('Tool paths cannot contain links or junctions')
    if not current.resolve().is_relative_to(project.resolve()):
        raise ValueError('Tool path escapes project')
    return current


def _verify(project, receipt):
    for relative, expected in receipt.get('artifacts', {}).items():
        path = contained(project, relative)
        if not path.is_file() or a.sha(path) != expected:
            raise ValueError('Broker evidence changed after completion')


def _reclassify_capture(project, receipt):
    """Downgrade stale success using immutable, receipt-bound page evidence."""
    if receipt.get('action') != 'capture' or receipt.get('status') != 'captured_pending_visual_review':
        return False
    artifacts = receipt.get('artifacts', {})
    metadata = f'{receipt["output"]}/capture.json'
    if metadata not in artifacts:
        raise ValueError('Capture reuse requires hash-bound metadata')
    report = a.read(contained(project, metadata))
    filename = report.get('text_file')
    if not isinstance(filename, str) or Path(filename).name != filename:
        raise ValueError('Capture reuse requires a bound page text file')
    text_path = f'{receipt["output"]}/{filename}'
    if (text_path not in artifacts or report.get('text_sha256') != artifacts[text_path]
            or report.get('requested_url') != receipt.get('requested_url')):
        raise ValueError('Capture page text/source binding is invalid')
    # _verify has checked every receipt hash before this function is called.
    body = contained(project, text_path).read_text(encoding='utf-8')
    status = public_capture.access_status(report.get('http_status'), report.get('title'), body)
    if status == 'captured_pending_visual_review':
        return False
    receipt['classification_correction'] = {
        'original_status':receipt['status'], 'original_success':receipt.get('success'),
        'previous_receipt_sha256':a.fingerprint(receipt), 'checked_at':a.now(),
        'classifier':'public-page-access/v2', 'corrected_status':status,
        'evidence_sha256':{metadata:artifacts[metadata], text_path:artifacts[text_path]},
    }
    receipt.update(status=status, success=False,
                   reason='Cached page is not accessible source content; original capture evidence preserved')
    return True


def process_request(root, episode_id, request_id):
    a.checked_id(episode_id); a.checked_id(request_id)
    cfg = a.config(root)
    if not cfg.get('public_tool_broker_enabled'):
        raise ValueError('Public tool broker is not enabled')
    row = a.read(root/'jobs'/f'{episode_id}.json')
    if row.get('id') != episode_id or row.get('mode') != 'production' or row.get('status') not in ('running', 'queued'):
        raise ValueError('Only active registered production can request public tools')
    project = a.project_dir(root, episode_id)
    request_path = contained(project, f'flow/public-tool-requests/{request_id}.json')
    result_path = contained(project, f'flow/public-tool-results/{request_id}.json')
    private = root/'public-tool-receipts'/episode_id/f'{request_id}.json'
    with a.locked(root/'public-tool-locks'/episode_id/f'{request_id}.lock'):
        if request_path.stat().st_size > 8192:
            raise ValueError('Public tool request exceeds 8 KiB')
        request = a.read(request_path)
        if not isinstance(request, dict):
            raise ValueError('Tool request must be an object')
        media = request.get('action') in ('inspect_media','transcribe_media')
        if media:
            _media_input(project,request)
        elif set(request) != {'action', 'url', 'output'}:
            raise ValueError('Request permits action, url and output only')
        if not media and (request['action'] not in ('capture', 'fetch_aihot') or not isinstance(request['url'], str) or len(request['url']) > 4096):
            raise ValueError('Only bounded capture and allowlisted AIHOT GET are supported')
        expected_output = f'flow/public-captures/{request_id}'
        if request['output'] != expected_output:
            raise ValueError('Capture output must be flow/public-captures/<request-id>')
        output = contained(project, expected_output)
        request_sha = a.fingerprint(request)
        if private.exists():
            saved = a.read(private)
            if saved.get('request_sha256') != request_sha:
                raise ValueError('Request ID is already bound to different input')
            if saved.get('status') == 'started':
                saved.update(status='interrupted_unknown', success=False,
                             reason='Earlier capture interrupted; use a new request ID after review')
                a.write(private, saved)
            _verify(project, saved)
            if _reclassify_capture(project, saved):
                a.write(private, saved)
            a.write(result_path, saved)
            return saved
        if not media:
            (_aihot_url if request['action'] == 'fetch_aihot' else public_capture.public_url)(request['url'])
        if output.exists():
            raise ValueError('Unreceipted capture output exists; preserve it and use a new request ID')
        receipt = dict(schema='public-tool-receipt/v1', episode_id=episode_id, request_id=request_id,
                       request_sha256=request_sha, action=request['action'], requested_url=request.get('url'),
                       output=expected_output, status='started', success=False, started_at=a.now(), artifacts={})
        limit = cfg.get('public_capture_max_requests_per_project', 24)
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('Public capture budget must be 1..100 requests per project')
        # Count trusted receipts, not worker-controlled request filenames. Removing
        # an old request cannot reset the budget, and concurrent IDs cannot race it.
        with a.locked(root/'public-tool-locks'/episode_id/'_budget.lock'):
            if sum(1 for _ in private.parent.glob('*.json')) >= limit:
                raise ValueError('Project public capture request budget exceeded')
            a.write(private, receipt)
        a.write(result_path, receipt)
        try:
            if request['action']=='transcribe_media':
                report=transcribe_local_media(project,request,output,cfg)
            elif media:
                report = inspect_media(project,request,output,cfg)
            elif request['action'] == 'fetch_aihot':
                report = fetch_aihot(request['url'], output)
            else:
                report = public_capture.capture(request['url'], output,
                            executable=cfg.get('public_capture_browser'), timeout_seconds=45)
            paths = ['capture.json']
            for key in ('screenshot', 'text_file', 'links_file','transcript_file'):
                if report.get(key):
                    value = report[key]
                    if Path(value).name != value:
                        raise ValueError('Capture returned an invalid evidence filename')
                    paths.append(value)
            for frame in report.get('frames',[]):
                value = frame['file']
                if Path(value).name != value:
                    raise ValueError('Inspection returned an invalid frame filename')
                paths.append(value)
            artifacts = {f'{expected_output}/{name}': a.sha(contained(project, f'{expected_output}/{name}')) for name in paths}
            receipt.update(status=report['status'], success=report['success'], artifacts=artifacts,
                           visual_review_required=request['action'] in ('capture','inspect_media'),
                           source_review_required=True, finished_at=a.now())
            if media:
                receipt.update(input_sha256=request['expected_sha256'],input_path=request['media_path'],
                               audio_review_performed=False,category=report.get('category'))
            if request['action']=='transcribe_media':
                receipt.update(listening_reviewed=False,quotes_verified=False,quote_review_required=True)
        except (OSError, ValueError, RuntimeError) as exc:
            receipt.update(status='capture_failed', reason=f'{type(exc).__name__}: {str(exc)[:400]}', finished_at=a.now())
        a.write(private, receipt)
        a.write(result_path, receipt)
        return receipt


def tick(root):
    cfg = a.config(root)
    if not cfg.get('public_tool_broker_enabled'):
        return []
    limit = cfg.get('public_capture_max_requests_per_project', 24)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('Public capture budget must be 1..100 requests per project')
    results = []
    for job in sorted((root/'jobs').glob('*.json')):
        try:
            row = a.read(job)
            if row.get('mode') != 'production' or row.get('status') not in ('running', 'queued'):
                continue
            project = a.project_dir(root, job.stem)
            directory = contained(project, 'flow/public-tool-requests')
            for index, request in enumerate(sorted(directory.glob('*.json'))):
                try:
                    if index >= limit:
                        raise ValueError('Project public capture request budget exceeded')
                    results.append(process_request(root, job.stem, request.stem))
                except (OSError, ValueError, TypeError, KeyError) as exc:
                    error = {'episode_id':job.stem, 'request_id':request.stem, 'success':False,
                             'status':'request_rejected', 'reason':f'{type(exc).__name__}: {str(exc)[:250]}'}
                    results.append(error)
                    try:
                        a.checked_id(request.stem)
                        target = contained(project, f'flow/public-tool-results/{request.stem}.json')
                        # Never replace a good result with a concurrent lock error.
                        if not target.exists():
                            a.write(target, error)
                    except (OSError, ValueError):
                        pass
        except (OSError, ValueError, TypeError, KeyError):
            continue
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--home', required=True); parser.add_argument('--once', action='store_true')
    args = parser.parse_args(argv); root = a.home(args.home)
    with a.locked(root/'public-tool-broker.lock'):
        while True:
            results = tick(root)
            # Health is private; it contains no hub keys or browser credentials.
            a.write(root/'public-tool-broker-health.json', {'at':a.now(), 'results':results, 'scheduled_production':False})
            if args.once:
                print(json.dumps(results, ensure_ascii=False)); return
            time.sleep(2)


if __name__ == '__main__':
    main()
