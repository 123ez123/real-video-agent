"""Reusable Commons video discovery from narration topics, no download-rights inference."""
import argparse,hashlib,json,time,urllib.parse,urllib.request
from pathlib import Path
from .core import write_json,PipelineError
from .reference_montage import concepts

QUERIES={'clock':'mechanical clock movement filetype:video','blender':'Blender modeling filetype:video','shooter':'first person shooter gameplay filetype:video','racing':'racing simulator gameplay filetype:video'}
FALLBACK_QUERIES={'clock':['clock mechanism filetype:video'], 'blender':['Blender modeling tutorial filetype:video'], 'shooter':['Xonotic gameplay filetype:video','OpenArena gameplay filetype:video'], 'racing':['TORCS filetype:video','SuperTuxKart filetype:video']}

def query_plan(captions):
    groups={}
    for c in captions:
        for concept in concepts(c['text']):
            groups.setdefault(concept,[]).append({'start':c['start'],'end':c['end'],'text':c['text']})
    return [{'concept':k,'query':QUERIES[k],'narration_spans':v}for k,v in groups.items()]


def search(query,limit=8):
    params={'action':'query','format':'json','generator':'search','gsrsearch':query,'gsrnamespace':6,'gsrlimit':limit,'prop':'imageinfo','iiprop':'url|size|extmetadata','origin':'*'}
    url='https://commons.wikimedia.org/w/api.php?'+urllib.parse.urlencode(params)
    req=urllib.request.Request(url,headers={'User-Agent':'RealVideoAgent/0.2 source and license discovery'})
    # Fixed verified public API; user-supplied values are only encoded search text.
    with urllib.request.urlopen(req,timeout=35) as r:data=r.read(8_000_001)
    if len(data)>8_000_000:raise PipelineError('Commons response exceeds limit')
    reply=json.loads(data);results=[]
    if not isinstance(reply,dict):raise PipelineError('Unexpected Commons API response')
    if reply.get('error'):
        error=reply['error']
        raise PipelineError('Commons API error: '+str(error.get('code','unknown'))+' '+str(error.get('info','')))
    for page in reply.get('query',{}).get('pages',{}).values():
        info=(page.get('imageinfo')or[{}])[0];ext=info.get('extmetadata',{})
        media_url=info.get('url','')
        if not urllib.parse.urlparse(media_url).path.lower().endswith(('.webm','.ogv','.mp4','.mov')):continue
        value=lambda k:ext.get(k,{}).get('value','')
        results.append({'title':page['title'],'pageid':page['pageid'],'source_url':info.get('descriptionurl'),'download_url':media_url,'size':info.get('size'),'width':info.get('width'),'height':info.get('height'),'duration':info.get('duration'),'license':value('LicenseShortName'),'license_url':value('LicenseUrl'),'artist_html':value('Artist'),'description_html':value('ImageDescription'),'rights_reviewed':False,'semantic_match_verified':False})
    return {'query':query,'api_url':url,'fetched_at':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'response_sha256':hashlib.sha256(data).hexdigest(),'results':results}


def discover(captions_file,out,expand=False):
    captions=json.loads(Path(captions_file).read_text())['captions'];plan=query_plan(captions);result={'query_plan':plan,'searches':[],'errors':[]}
    for q in plan:
        queries=[q['query']]+(FALLBACK_QUERIES.get(q['concept'],[]) if expand else [])
        for query in queries:
            try:result['searches'].append({'concept':q['concept'],**search(query)})
            except Exception as e:result['errors'].append({'concept':q['concept'],'query':query,'error':str(e),'status':'not completed; no mock fallback'})
    found={s['concept'] for s in result['searches'] if s['results']}
    result['unfilled_concepts']=[q['concept'] for q in plan if q['concept'] not in found]
    write_json(out,result);return result

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('captions');p.add_argument('out');p.add_argument('--expand',action='store_true');a=p.parse_args();d=discover(a.captions,a.out,expand=a.expand);print(json.dumps({'searches':len(d['searches']),'candidates':sum(len(s['results'])for s in d['searches']),'unfilled_concepts':d['unfilled_concepts'],'errors':d['errors']},ensure_ascii=False))
