"""Bind reviewed acquisitions and captions into a reproducible render project."""
from __future__ import annotations
import argparse,json,shutil
from pathlib import Path
from .core import ROOT,PipelineError,sha,write_json,clean_text


def prepare(acquisition_file, review_file, captions_file, reference_video, project, total=60):
    acquisition_file=Path(acquisition_file);review=json.loads(Path(review_file).read_text())
    if review.get('acquisition_sha256')!=sha(acquisition_file) or not review.get('reviewer'):
        raise PipelineError('Review must bind exact acquisition report and name reviewer')
    if review.get('scope')!='local-preview-only':
        raise PipelineError('Only local preview scope is implemented')
    data=json.loads(acquisition_file.read_text());approved={x['pageid']:x for x in review.get('assets',[]) if x.get('visual_reviewed') is True}
    assets=[]
    for candidate in data['downloaded']:
        item=approved.get(candidate['pageid'])
        if not item:continue
        p=Path(candidate['local_file']).resolve()
        if not p.is_relative_to(ROOT) or not p.is_file() or sha(p)!=candidate['fetch_evidence']['sha256']:
            raise PipelineError('Reviewed video file missing, unsafe or changed')
        if not item.get('illustration_label') or not item.get('rights_note'):
            raise PipelineError('Review needs accurate scene/rights context')
        extent=item.get('range',[candidate['motion_range']['start'],candidate['motion_range']['end']])
        if not 0<=extent[0]<extent[1]<=candidate['duration']:
            raise PipelineError('Reviewed range outside source duration')
        author=clean_text(candidate['artist_html'])
        assets.append({'id':'commons-'+str(candidate['pageid']),'concepts':[candidate['concept']],
                       'file':str(p.relative_to(ROOT)),'range':extent,'max_total':extent[1]-extent[0],
                       'credit':author+' · '+candidate['license']+' · Wikimedia Commons',
                       'label':item['illustration_label'],'license':candidate['license'],
                       'source_url':candidate['source_url'],'rights_note':item['rights_note'],
                       'source_sha256':candidate['fetch_evidence']['sha256'],'source_acquisition':candidate['fetch_evidence']})
    required={x['concept'] for x in data['downloaded']}
    if data.get('unfilled_concepts') or required!={c for a in assets for c in a['concepts']}:
        raise PipelineError('Missing/rejected concept; retrieve more footage before rendering')
    reference_video=Path(reference_video).resolve();captions_file=Path(captions_file).resolve()
    if not reference_video.is_file():raise PipelineError('Reference input missing')
    project=Path(project).resolve();project.mkdir(parents=True,exist_ok=True)
    if not project.is_relative_to(ROOT):raise PipelineError('Project must be inside repository workspace')
    write_json(project/'project.json',{'reference_video':str(reference_video),'reference_sha256':sha(reference_video),
         'duration':total,'acquisition_sha256':sha(acquisition_file),'review_sha256':sha(review_file),
         'scope':'local-preview-only','pipeline':'live search -> bounded acquisition/cache -> visual review -> automated cuts'})
    write_json(project/'assets.json',{'assets':assets,'publication_authorized':False})
    target=project/'reviewed-captions.json'
    if target!=captions_file:shutil.copyfile(captions_file,target)
    return {'project':str(project),'assets':len(assets),'duration':total,'publication_authorized':False}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['acquisition','review','captions','reference','project']:p.add_argument(name)
    p.add_argument('--duration',type=float,default=60);a=p.parse_args()
    print(json.dumps(prepare(a.acquisition,a.review,a.captions,a.reference,a.project,a.duration),ensure_ascii=False))
