#!/usr/bin/env python3
"""Ordered, bounded batch with verified resume; never auto-retry failures."""
import argparse,hashlib,json,pathlib,subprocess,sys,datetime,urllib.parse
from real_video_agent.download_support import write_json, media_identity_matches

def digest(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
 return h.hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument('manifest');p.add_argument('--out',required=True);p.add_argument('--reverse',action='store_true');p.add_argument('--resume',action='store_true');a=p.parse_args();items=json.loads(pathlib.Path(a.manifest).read_text(encoding="utf-8"))
 if not isinstance(items,list) or not 1<=len(items)<=10:raise ValueError('Batch requires 1 to 10 reviewed source records')
 for i in items:
  if not all(isinstance(i.get(k),str) and i[k] for k in ['url','page','author']):raise ValueError('Each item needs observed url, original page, and author')
  if 'expected_media_id' in i and (not isinstance(i['expected_media_id'],str) or not i['expected_media_id']):raise ValueError('Expected media ID must be a nonempty string')
 if a.reverse:items.reverse()
 root=pathlib.Path(a.out).resolve();identity=json.dumps(items,ensure_ascii=False,sort_keys=True)
 if root.exists():
  if not a.resume:raise ValueError('Existing batch requires explicit --resume')
  if not (root/'manifest.json').exists() or (root/'manifest.json').read_text(encoding="utf-8")!=identity:raise ValueError('Resume manifest differs; old attempts remain untouched')
 else:root.mkdir(parents=True);(root/'manifest.json').write_text(identity, encoding="utf-8")
 summary=[];restricted_hosts=set();canceled=False
 write_json(root/'running.json',{'status':'running','expected':len(items),'completed':0,'items':[]})
 for n,item in enumerate(items):
  target=root/f'{n:03}';record=target/'attempt.json';reused=False
  host=urllib.parse.urlparse(item['url']).hostname
  if canceled or host in restricted_hosts:
   d={'status':'not_started_due_to_prior_restriction','failure_category':'canceled' if canceled else 'access_restriction'};code=1
  elif target.exists():
   d=json.loads(record.read_text(encoding="utf-8")) if record.exists() else {'status':'uncertain_existing_attempt'};code=1
   if d.get('status')=='downloaded_and_decode_verified' and d.get('requested_url')==item['url'] and d.get('page_url')==item['page'] and d.get('observed_author')==item['author']:
    f=pathlib.Path(d['file']).resolve()
    if not media_identity_matches(d,item.get('expected_media_id')):d=dict(d,status='prior_media_identity_mismatch',failure_category='source_identity_mismatch')
    elif f.is_relative_to(target.resolve()) and f.is_file() and digest(f)==d.get('sha256'):code=0;reused=True
    else:d=dict(d,status='prior_file_missing_or_changed')
   # Failed, canceled, pending or untrusted records are never retried by resume.
  else:
   cmd=[sys.executable,str(pathlib.Path(__file__).with_name('acquire.py')),'--url',item['url'],'--page',item['page'],'--author',item['author'],'--out',str(target)]
   if item.get('direct'):cmd.append('--direct')
   for key in ('max_height','max_bytes'):
    if key in item:cmd.extend(['--'+key.replace('_','-'),str(item[key])])
   for key,flag in [('title','--title'),('reuse_permission','--rights-note'),('footage_type','--footage-type'),('expected_media_id','--expected-media-id')]:
    if item.get(key):cmd.extend([flag,str(item[key])])
   try:r=subprocess.run(cmd,text=True,capture_output=True,encoding="utf-8",errors="replace")
   except KeyboardInterrupt:
    write_json(root/'running.json',{'status':'canceled','expected':len(items),'completed':len(summary),'items':summary,'interrupted_index':n,'note':'Inspect the interrupted attempt before retrying; previous summary preserved.'})
    raise
   (root/f'{n:03}-runner.log').write_text(r.stdout+r.stderr, encoding="utf-8");code=r.returncode
   d=json.loads(record.read_text(encoding="utf-8")) if record.exists() else {'status':'failed_before_attempt_record','error':r.stderr[-2000:]}
   if code==0:
    f=pathlib.Path(d.get('file','')).resolve()
    good=d.get('status')=='downloaded_and_decode_verified' and d.get('requested_url')==item['url'] and d.get('page_url')==item['page'] and d.get('observed_author')==item['author'] and f.is_relative_to(target.resolve()) and f.is_file() and digest(f)==d.get('sha256')
    if not media_identity_matches(d,item.get('expected_media_id')):code=1;d=dict(d,status='downloaded_media_identity_mismatch',failure_category='source_identity_mismatch')
    elif not good:code=1;d=dict(d,status='download_success_not_verifiable')
  if d.get('failure_category') in ('access_restriction','authentication_required','drm_restricted'):restricted_hosts.add(host)
  if d.get('status')=='canceled':canceled=True
  summary.append({'index':n,'page':item['page'],'url':item['url'],'author':d.get('source_author') or d.get('preflight',{}).get('uploader') or d.get('observed_author',item['author']),'title':d.get('source_title') or d.get('preflight',{}).get('title') or d.get('observed_title') or item.get('title'),'status':d['status'],'failure_category':d.get('failure_category'),'returncode':code,'reused_verified_file':reused,'attempt_record':str(record) if record.exists() else None,'sha256':d.get('sha256'),'bytes':d.get('size_bytes') or 0,'duration_seconds':d.get('duration_seconds'),'video_streams':d.get('video_streams',[]),'decode':d.get('decode'),'reuse_permission':item.get('reuse_permission') or d.get('reuse_permission','not_determined')})
  write_json(root/'running.json',{'status':'running','expected':len(items),'completed':len(summary),'items':summary})
 result={'expected':len(items),'verified':sum(i['returncode']==0 for i in summary),'unavailable':sum(i['returncode']!=0 for i in summary),'bytes_verified':sum(i['bytes'] for i in summary if i['returncode']==0),'unique_hashes':len({i['sha256'] for i in summary if i['returncode']==0}),'items':summary}
 write_json(root/'summary.json',summary)
 write_json(root/'running.json',{'status':'completed',**result})
 with (root/'runs.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps({'time':datetime.datetime.now(datetime.timezone.utc).isoformat(),**result})+'\n')
 print(json.dumps(result,ensure_ascii=True,indent=2));return 0 if result['unavailable']==0 else 1
if __name__=='__main__':sys.exit(main())
