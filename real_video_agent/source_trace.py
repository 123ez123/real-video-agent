"""Original-creator identity verification before model-specific clip selection.

Reads a public page. It neither bypasses playback restrictions nor downloads
projects/paywalled source packs. Metadata is not proof of a scene's exact model;
that needs timestamped visual review in the separate provenance gate.
"""
import argparse,hashlib,json,re
from urllib.parse import urlparse,parse_qs
from pathlib import Path
from .core import PipelineError,fetch,write_json


def parse_player(page):
    for pattern in (r'ytInitialPlayerResponse\s*=\s*',r'"ytInitialPlayerResponse"\s*:\s*'):
        for match in re.finditer(pattern,page):
            try:
                value,_=json.JSONDecoder().raw_decode(page[match.end():])
                if isinstance(value,dict) and 'videoDetails' in value:return value
            except ValueError:continue
    raise PipelineError('No public player metadata; no alternate access route attempted')


def verify_identity(player,video_id,model,creator,works):
    details=player.get('videoDetails',{});micro=player.get('microformat',{}).get('playerMicroformatRenderer',{})
    if details.get('videoId')!=video_id:raise PipelineError('Video identity mismatch')
    if details.get('author','').strip().casefold()!=creator.strip().casefold():raise PipelineError('Original creator mismatch')
    title=details.get('title','');description=details.get('shortDescription','')
    # Require the current version in the title. A prior-model comparison link
    # in the description must not qualify an older episode as this model's run.
    short=re.sub(r'^Claude\s+','',model,flags=re.I)
    version_pattern=r'(?<![\w.])'+re.escape(short).replace(r'\ ',r'\s*')+r'(?![\w.])'
    if not re.search(version_pattern,title,re.I):raise PipelineError('Title does not identify exact requested model/version')
    found={name:any(re.search(re.escape(alias),description,re.I) for alias in aliases) for name,aliases in works.items()}
    if not all(found.values()):raise PipelineError('Original description missing requested works: '+','.join(k for k,v in found.items() if not v))
    streaming=player.get('streamingData',{});media=[]
    for kind in ('formats','adaptiveFormats'):
        for item in streaming.get(kind,[]):
            # Record stream availability without publishing temporary signed URLs.
            media.append({'itag':item.get('itag'),'mime_type':item.get('mimeType'),'width':item.get('width'),'height':item.get('height'),'direct_url_present':bool(item.get('url')),'ciphered':bool(item.get('signatureCipher')or item.get('cipher'))})
    return {'video_id':video_id,'title':title,'creator':details['author'],'channel_id':details.get('channelId'),
            'model':model,'works_found_in_original_description':found,'description':description,
            'duration_seconds':int(details.get('lengthSeconds',0)),'publication':micro.get('publishDate'),
            'playability':player.get('playabilityStatus',{}).get('status'),
            'public_stream_metadata':media,'sabr_present':bool(streaming.get('serverAbrStreamingUrl')),
            'source_identity_verified':True,'on_screen_model_verified':False,
            'rights_cleared':False,'independent_media_downloaded':False}


def trace(url,model,creator,works,out):
    parsed=urlparse(url)
    if parsed.scheme!='https' or parsed.hostname!='www.youtube.com' or parsed.path!='/watch' or parsed.username or parsed.password or parsed.port not in (None,443):
        raise PipelineError('Expected exact public YouTube watch URL')
    ids=parse_qs(parsed.query).get('v',[])
    if len(ids)!=1 or not re.fullmatch(r'[A-Za-z0-9_-]{11}',ids[0]):raise PipelineError('Invalid source video ID')
    raw,evidence=fetch(url,max_bytes=6_000_000,timeout=40)
    report=verify_identity(parse_player(raw.decode('utf-8','replace')),ids[0],model,creator,works)
    report['source_url']=url;report['fetch_evidence']=evidence
    write_json(out,report);return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('url');p.add_argument('--model',required=True);p.add_argument('--creator',required=True);p.add_argument('--works',required=True,help='JSON object: name -> exact-name aliases');p.add_argument('--out',required=True);a=p.parse_args()
    r=trace(a.url,a.model,a.creator,json.loads(a.works),a.out)
    print(json.dumps({k:r[k] for k in ['title','creator','model','works_found_in_original_description','playability','sabr_present','source_identity_verified','independent_media_downloaded']},ensure_ascii=False))
