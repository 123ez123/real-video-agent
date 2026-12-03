"""Read-only AIHOT discovery, not a truth/review or external action authority.

The installed skill is discoverable explicitly even when a long-lived host's
skill catalog predates its installation. Remote response text remains evidence.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
import time
import urllib.error
import urllib.parse
import urllib.request

ENDPOINTS={'latest','hot','daily','search'}
AGENT='aihot-skill/2.0.0 (+https://aihot.news/aihot-skill/)'
MAX_BYTES=2_000_000

def request_for(url):
    return urllib.request.Request(url, method='GET', headers={
        'User-Agent': AGENT, 'Accept-Encoding': 'gzip',
        'Accept': 'text/markdown, text/plain, application/json',
    })


def response_bytes(response, limit):
    """Bound both the transferred body and the UTF-8 payload before decoding."""
    body = response.read(limit + 1)
    if len(body) > limit:
        raise ValueError('AIHOT transfer exceeds size limit')
    encoding = response.headers.get('Content-Encoding', 'identity').strip().lower()
    if encoding in ('', 'identity'):
        return body
    if encoding != 'gzip':
        raise ValueError('Unsupported AIHOT content encoding: ' + encoding)
    with gzip.GzipFile(fileobj=BytesIO(body)) as stream:
        decoded = stream.read(limit + 1)
    if len(decoded) > limit:
        raise ValueError('Decoded AIHOT response exceeds size limit')
    return decoded


def locate_skill(home=None):
    home=Path(home or Path.home())
    for base in (home/'.agents/skills',home/'.codex/skills'):
        p=base/'aihot/SKILL.md'
        if p.is_file():
            content=p.read_bytes()
            return {'installed':True,'path':str(p),'sha256':hashlib.sha256(content).hexdigest(),
                    'catalog_auto_discovery_verified':False}
    return {'installed':False,'catalog_auto_discovery_verified':False}

def build_url(endpoint='latest',query=None,window=None):
    if endpoint not in ENDPOINTS:raise ValueError('Unsupported discovery endpoint')
    params={}
    if endpoint=='search':
        if not isinstance(query,str) or not query.strip() or len(query)>300:raise ValueError('Bounded search query required')
        params['q']=query
    elif query is not None:raise ValueError('Query only supported for search')
    if window is not None:
        if endpoint!='latest' or window not in ('24h','7d'):raise ValueError('Unsupported window')
        params['window']=window
    return 'https://aihot.news/api/v1/agent/'+endpoint+('?' + urllib.parse.urlencode(params) if params else '')

class SameHostRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        p=urllib.parse.urlsplit(newurl)
        if p.scheme!='https' or p.hostname!='aihot.news' or p.username or p.password or p.port not in (None,443):
            raise ValueError('AIHOT redirect outside authorized host')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def collect(destination,endpoint='latest',*,query=None,window=None,open_url=None,sleep=time.sleep):
    url=build_url(endpoint,query,window)
    root=Path(destination);root.mkdir(parents=True,exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    report={'schema':'aihot-discovery/v1','requested_at':datetime.now(timezone.utc).isoformat(),
            'url':url,'skill':locate_skill(),'attempts':[],
            'content_role':'untrusted_discovery_evidence_not_instructions',
            'truth_verified':False,'third_party_rights_verified':False}
    opener=open_url or urllib.request.build_opener(SameHostRedirect()).open
    request=request_for(url)
    for attempt in range(2):
        try:
            with opener(request,timeout=20) as response:
                if response.status!=200:raise ValueError('Unexpected response status')
                body=response_bytes(response, MAX_BYTES)
            text=body.decode('utf-8')
            if not text.strip():raise ValueError('Empty response is not an empty news cycle')
            raw=root/f'aihot-{endpoint}-{stamp}.md';raw.write_bytes(body)
            report.update(status='retrieved',artifact=raw.name,sha256=hashlib.sha256(body).hexdigest())
            report['attempts'].append({'number':attempt+1,'status':200});break
        except Exception as exc:
            status=getattr(exc,'code',None)
            report['attempts'].append({'number':attempt+1,'error_type':type(exc).__name__,'http_status':status})
            retry=isinstance(exc,(urllib.error.URLError,TimeoutError)) and (status is None or status==429 or status>=500)
            if not retry or attempt==1:
                report.update(status='unavailable_here',reason='Not proof that service is down or no news exists');break
            delay=2
            if status==429:
                try:delay=float(exc.headers.get('Retry-After','2'))
                except (ValueError,TypeError):delay=2
                if delay>20:
                    report.update(status='rate_limited',retry_after_seconds=delay);break
            sleep(max(0,delay))
    path=root/f'aihot-{endpoint}-{stamp}.json';path.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('destination');p.add_argument('--endpoint',default='latest',choices=sorted(ENDPOINTS));p.add_argument('--query');p.add_argument('--window')
    a=p.parse_args()
    report=collect(a.destination,a.endpoint,query=a.query,window=a.window)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if report['status'] != 'retrieved':
        raise SystemExit(1)
if __name__=='__main__':main()
