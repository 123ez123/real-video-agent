#!/usr/bin/env python3
"""Single-source acquisition; standard downloader only, no access bypass."""
import argparse,datetime,hashlib,json,pathlib,subprocess,sys,urllib.request,urllib.parse,ipaddress,shutil,math
from real_video_agent.download_support import write_json, digest, classify_failure, run_logged, artifact_inventory, media_identity_matches

def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
def format_selector(max_height):
 if max_height is None:return 'bv*+ba/b'
 # The '?' filter modifier also admits unknown heights; actual dimensions are
 # still checked by ffprobe after download. Known over-cap formats stay excluded.
 return f'bv*[height<=?{max_height}]+ba/b[height<=?{max_height}]'
def url(s):
 u=urllib.parse.urlparse(s)
 if u.scheme!='https' or not u.hostname or u.username or u.password or u.port not in (None,443): raise ValueError('Only public HTTPS URLs without credentials or custom ports are accepted')
 if u.hostname.lower()=='localhost' or u.hostname.lower().endswith(('.localhost','.local','.internal')):raise ValueError('Local hostname rejected')
 try: ip=ipaddress.ip_address(u.hostname)
 except ValueError: ip=None
 if ip is not None and not ip.is_global:raise ValueError('Non-public address rejected')
 return s
class PublicRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,req,fp,code,msg,headers,newurl):
  url(newurl)
  return super().redirect_request(req,fp,code,msg,headers,newurl)

def main():
 p=argparse.ArgumentParser();p.add_argument('--url');p.add_argument('--page',required=True);p.add_argument('--author',required=True);p.add_argument('--title');p.add_argument('--expected-media-id');p.add_argument('--rights-note',default='not_determined');p.add_argument('--footage-type',default='unreviewed');p.add_argument('--out',required=True);p.add_argument('--direct',action='store_true');p.add_argument('--verify-file');p.add_argument('--max-bytes',type=int,default=500*1024*1024);p.add_argument('--max-height',type=int);p.add_argument('--inspect-only',action='store_true');p.add_argument('--download-timeout',type=int,default=600);a=p.parse_args()
 if a.max_bytes<=0 or a.download_timeout<=0 or (a.max_height is not None and a.max_height<=0):raise ValueError('Limits must be positive')
 if a.inspect_only and (a.direct or a.verify_file):raise ValueError('Inspect-only uses the standard metadata extractor')
 if a.expected_media_id is not None and (not a.expected_media_id or a.direct or a.verify_file):raise ValueError('Expected media identity requires a standard extractor download; direct/file verification cannot establish it')
 url(a.page)
 if not a.verify_file: url(a.url or '')
 out=pathlib.Path(a.out).resolve()
 if out.exists() and any(out.iterdir()): raise ValueError('Attempt directory is not empty; choose a new directory to preserve evidence')
 out.mkdir(parents=True,exist_ok=True)
 rec={'schema':'source-acquisition/v2','implementation_sha256':digest(__file__),'started_utc':now(),'page_url':a.page,'observed_author':a.author,'observed_title':a.title,'requested_url':a.url,'route':'existing-file' if a.verify_file else ('direct-https' if a.direct else 'yt-dlp'),'status':'pending','stage':'dependencies','semantic_review':'not_performed','reuse_permission':a.rights_note,'footage_type':a.footage_type,'decode':{'status':'not_run'},'size_bytes':None,'sha256':None,'duration_seconds':None,'video_streams':[],'quality_policy':{'max_height':a.max_height,'selection':('explicit_direct_asset' if a.direct else ('best_available' if a.max_height is None else 'explicit_height_cap')),'max_bytes':a.max_bytes}}
 def save(): write_json(out/'attempt.json',rec)
 def stage(value): rec['stage']=value;save()
 def reject_html(f):
  with f.open('rb') as media: head=media.read(1024).lstrip(b'\xef\xbb\xbf \r\n\t').lower()
  if head.startswith((b'<html',b'<!doctype html',b'<?xml')):
   rec['failure_category']='non_video_media_response'
   raise RuntimeError('Media response is HTML/XML, not video; retained locally for inspection')
 save()
 try:
  for tool in ('ffmpeg','ffprobe'):
   if not shutil.which(tool):raise FileNotFoundError('Required tool missing: '+tool)
  if a.verify_file: f=pathlib.Path(a.verify_file).resolve()
  elif a.direct:
   stage('download')
   f=out/'source.mp4'
   if f.exists(): raise RuntimeError('Output already exists; use a new attempt directory')
   with urllib.request.build_opener(PublicRedirect()).open(a.url,timeout=30) as response, f.open('xb') as target:
    rec['response_content_type']=response.headers.get('Content-Type');rec['http_status']=response.status;n=0
    while True:
     chunk=response.read(1024*1024)
     if not chunk:break
     n+=len(chunk)
     if n>a.max_bytes:raise RuntimeError('Maximum download bytes exceeded')
     target.write(chunk)
  else:
   fmt=format_selector(a.max_height)
   cmd=[sys.executable,'-m','yt_dlp','--ignore-config','--compat-options','no-certifi','--no-playlist','--no-overwrites','--no-progress','--socket-timeout','20','--retries','1','--fragment-retries','1','--max-filesize',str(a.max_bytes),'--write-info-json','--restrict-filenames','--merge-output-format','mp4','-f',fmt,'-o',str(out/'source.%(ext)s'),'--',a.url]
   if shutil.which('node'):cmd[3:3]=['--js-runtimes','node']
   inspect=cmd[:];inspect[3:3]=['--simulate','--dump-single-json']
   stage('metadata')
   pre=run_logged(inspect,out/'preflight-private.log',120);(out/'preflight.log').write_text(pre.stderr,encoding='utf-8')
   if pre.returncode:raise RuntimeError('Metadata inspection failed: '+pre.stderr[-4000:])
   metadata=json.loads(pre.stdout);write_json(out/'preflight-private.json',metadata)
   rec['expected_media_id']=a.expected_media_id
   rec['preflight']={k:metadata.get(k) for k in ['id','title','uploader','uploader_id','webpage_url','duration','width','height','format_id','availability']};save()
   if a.expected_media_id and (metadata.get('id') is None or str(metadata['id'])!=a.expected_media_id):raise ValueError('Source media identity mismatch during preflight: expected '+a.expected_media_id+', observed '+str(metadata.get('id')))
   rec['available_formats']=[{k:f.get(k) for k in ('format_id','ext','width','height','fps','vcodec','acodec','filesize','filesize_approx','has_drm')} for f in metadata.get('formats',[])]
   rec['observed_title']=a.title or metadata.get('title')
   rec['source_title']=metadata.get('title');rec['source_author']=metadata.get('uploader');save()
   if metadata.get('_type') in ('playlist','multi_video'):raise RuntimeError('Playlist expansion requires separately reviewed manifest; not downloaded')
   if metadata.get('is_live'):raise RuntimeError('Live stream requires a separate bounded recording workflow')
   if metadata.get('has_drm'):raise RuntimeError('DRM protected media is not supported')
   if a.inspect_only:
    rec['status']='metadata_inspected_not_downloaded';return 0
   stage('download')
   r=run_logged(cmd,out/'downloader.log',a.download_timeout)
   for candidate in out.glob('source.*'):
    if candidate.suffix in ('.mp4','.webm','.m4a','.mkv'):
     with candidate.open('rb') as media: head=media.read(512).lstrip().lower()
     if head.startswith((b'<html',b'<!doctype html')):
      rec['failure_category']='non_video_media_response';rec['media_response_excerpt']=head.decode('utf-8','replace')
      raise RuntimeError('Media endpoint returned HTML instead of video/audio; inspect preserved response and downloader log. Do not auto-retry through alternate hosts.')
   if r.returncode:raise RuntimeError((r.stderr or r.stdout)[-4000:])
   fragments=[x.name for x in out.iterdir() if x.name.endswith(('.part','.ytdl')) or (x.name.startswith('source.f') and x.suffix in ('.mp4','.webm','.m4a'))]
   if fragments:rec['incomplete_files']=fragments;raise RuntimeError('Incomplete transfers or unmerged streams remain')
   files=[x for x in out.glob('source.*') if x.suffix not in ['.json','.part','.ytdl']]
   if len(files)!=1:raise RuntimeError('No unique complete media file; inspect downloader log')
   f=files[0]
   if f.stat().st_size==0:raise RuntimeError('Zero-byte media file')
   info=out/'source.info.json'
   if info.exists():
    metadata=json.loads(info.read_text(encoding='utf-8'));rec['extracted_metadata']={k:metadata.get(k) for k in ['id','title','uploader','uploader_id','webpage_url','duration','extractor','upload_date','license']}
   save()
   if not media_identity_matches(rec,a.expected_media_id):raise ValueError('Source media identity mismatch after download: expected '+a.expected_media_id+', observed '+str(rec.get('extracted_metadata',{}).get('id')))
  if f.stat().st_size>a.max_bytes:raise RuntimeError('File exceeds maximum bytes')
  rec.update(file=str(f),size_bytes=f.stat().st_size,sha256=digest(f))
  reject_html(f)
  stage('probe')
  probe=run_logged(['ffprobe','-protocol_whitelist','file','-v','error','-show_format','-show_streams','-of','json',str(f)],out/'probe.log',30)
  if probe.returncode:raise RuntimeError('ffprobe failed: '+probe.stderr[-2000:])
  d=json.loads(probe.stdout);write_json(out/'probe.json',d)
  streams=[s for s in d['streams'] if s.get('codec_type')=='video' and not s.get('disposition',{}).get('attached_pic') and s.get('width',0)>0 and s.get('height',0)>0]
  duration=float(d['format'].get('duration',0))
  if not streams or not math.isfinite(duration) or duration<=0:raise RuntimeError('No valid video stream/duration')
  rec.update(duration_seconds=duration,video_streams=[{k:s.get(k) for k in ['codec_name','width','height']} for s in streams],audio_stream_count=sum(s.get('codec_type')=='audio' for s in d['streams']))
  expected=rec.get('preflight',{}).get('duration')
  if expected and abs(duration-float(expected))>max(2,float(expected)*0.02):raise RuntimeError(f'Duration mismatch: expected {expected}, actual {duration}')
  if a.max_height is not None and any(v['height']>a.max_height for v in streams):raise RuntimeError('Actual video exceeds the explicit height cap; no transcoding or silent downgrade performed')
  stage('decode');rec['decode']={'status':'running'};save()
  r=run_logged(['ffmpeg','-nostdin','-xerror','-protocol_whitelist','file','-v','error','-i',str(f),'-map','0:v','-map','0:a?','-f','null','-'],out/'decode.log',max(240,min(1800,int(duration*3))))
  rec['decode']={'status':'passed' if not r.returncode and not r.stderr.strip() else 'failed','returncode':r.returncode,'all_video_audio_streams':True,'log':'decode.log'}
  if r.returncode or r.stderr.strip():raise RuntimeError('Decode verification failed: '+r.stderr[-2000:])
  h=hashlib.sha256()
  with f.open('rb') as src:
   for chunk in iter(lambda:src.read(1024*1024),b''):h.update(chunk)
  rec.update(status=('existing_file_decode_verified' if a.verify_file else 'downloaded_and_decode_verified'),file=str(f),size_bytes=f.stat().st_size,sha256=h.hexdigest(),duration_seconds=float(d['format']['duration']),video_streams=[{k:s.get(k) for k in ['codec_name','width','height']} for s in streams])
 except KeyboardInterrupt:
  rec.update(status='canceled',failure_category='canceled',error='Local execution interrupted')
 except Exception as e:
  rec.update(status='failed_or_blocked',error=str(e),exception=type(e).__name__,failure_category=rec.get('failure_category') or classify_failure(e,rec['stage']))
  if rec['decode']['status']=='running':rec['decode']['status']='incomplete'
 finally:
  rec['artifacts']=artifact_inventory(out);rec['finished_utc']=now();save();print(json.dumps(rec,ensure_ascii=True,indent=2))
 return 0 if rec['status'] in ('downloaded_and_decode_verified','existing_file_decode_verified','metadata_inspected_not_downloaded') else 1
if __name__=='__main__':sys.exit(main())
