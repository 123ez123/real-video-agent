"""Offline contracts. Mock media do not prove source authenticity or visual truth."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from real_video_agent import official_media as m
from real_video_agent.core import PipelineError
from real_video_agent.cli import main

PAGE = '<html><video src="https://cdn.example.com/demo.mp4"></video></html>'
VIDEO = b'\x00\x00\x00\x20ftyp' + b'test-video'


def evidence(url,raw,ctype='text/html'):
    return dict(url=url,final_url=url,status=200,content_type=ctype,sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))


@pytest.fixture
def project(tmp_path,monkeypatch):
    def fetch(url,hosts,limit,timeout=45):
        raw=VIDEO if url.endswith('.mp4') else PAGE.encode()
        return raw,evidence(url,raw)
    monkeypatch.setattr(m,'bounded_fetch',fetch)
    monkeypatch.setattr(m,'probe',lambda p: {'format':{'duration':'10'},'streams':[{'codec_type':'video','width':640,'height':360}]})
    report=m.discover_official('https://example.com/model',tmp_path,'Example 2',['cdn.example.com'])
    return tmp_path,report['candidates'][0]['id']


def reviewed_input(directory,ident):
    discovery=m.load_discovery(directory)
    item=m.acquire_official(directory,[ident])['downloads'][0]
    proof=dict(model='Example 2',creator='Official creator',primary_source_url='https://example.com/model',
               work='Example scene',evidence_quote='Official page calls this Example 2 output',
               evidence_source_url='https://example.com/model',reviewer='Human reviewer',
               source_video_sha256=item['sha256'],asset_sha256=item['sha256'],
               source_identity_reviewed=True,on_screen_result_reviewed=True,
               evidence_type='original-creator-demonstration',is_illustrative_substitute=False)
    record=dict(candidate_id=ident,page_sha256=discovery['page_evidence']['sha256'],
                model_provenance=proof,reviewed_ranges=[dict(start=1,end=4,description='Person moving')])
    path=directory/'review.json';path.write_text(json.dumps({'reviews':[record]}))
    return path,record


def test_extracts_html_and_json_escaped_media_but_no_unknown_hosts():
    page='''<video src="/demo.mp4"></video><source data-src="https://cdn.example.com/a.webm?x=1&amp;y=2">
    <a href="https://evil.example/x.mp4">wrong</a>
    <script>self.push("{\\"src\\":\\"https:\\/\\/cdn.example.com\\/space name.mp4\\"}")</script>
    <a href="https://user:password@cdn.example.com/secret.mp4">bad</a>'''
    result=m.extract_media(page,'https://example.com/page',['example.com','cdn.example.com'])
    urls={x['download_url'] for x in result}
    assert urls=={'https://example.com/demo.mp4','https://cdn.example.com/a.webm?x=1&y=2','https://cdn.example.com/space%20name.mp4'}
    assert all(x['source_identity_reviewed'] is False for x in result)


def test_discover_persists_original_bytes_and_no_truth_claim(project):
    directory,ident=project
    report=m.load_discovery(directory)
    assert (directory/'source-page.html').read_text()==PAGE
    assert report['official_identity_verified'] is False
    assert report['publication_authorized'] is False


def test_changed_page_fails_closed(project):
    directory,ident=project
    (directory/'source-page.html').write_text('changed')
    with pytest.raises(PipelineError,match='snapshot changed'):m.acquire_official(directory,[ident])


def test_download_and_review_preserve_hashes_and_ranges(project):
    directory,ident=project
    review,_=reviewed_input(directory,ident)
    result=m.review_official(directory,review)
    asset=result['assets'][0]
    assert asset['sha256']==hashlib.sha256(VIDEO).hexdigest()
    assert Path(asset['path']).read_bytes()==VIDEO
    assert asset['reviewed_ranges'][0]['start']==1
    assert asset['rights_cleared_for_publication'] is False
    assert result['publication_authorized'] is False


@pytest.mark.parametrize('failure',['hash','model','source','page','range','description','unreviewed','duplicate'])
def test_review_rejects_wrong_evidence(project,failure):
    directory,ident=project
    path,record=reviewed_input(directory,ident)
    if failure=='hash':record['model_provenance']['asset_sha256']='a'*64
    if failure=='model':record['model_provenance']['model']='Example 1'
    if failure=='source':record['model_provenance']['primary_source_url']='https://other.example.com/'
    if failure=='page':record['page_sha256']='a'*64
    if failure=='range':record['reviewed_ranges'][0]['end']=11
    if failure=='description':record['reviewed_ranges'][0]['description']=''
    if failure=='unreviewed':record['model_provenance']['on_screen_result_reviewed']=False
    path.write_text(json.dumps({'reviews':[record,record] if failure=='duplicate' else [record]}))
    with pytest.raises(PipelineError):m.review_official(directory,path)
    assert not (directory/'reviewed-assets.json').exists()


def test_changed_download_cannot_be_reused_or_reviewed(project):
    directory,ident=project
    review,_=reviewed_input(directory,ident)
    item=json.loads((directory/'acquisition.json').read_text())['downloads'][0]
    (directory/item['file']).write_bytes(b'changed')
    with pytest.raises(PipelineError,match='bytes changed'):m.acquire_official(directory,[ident])
    with pytest.raises(PipelineError,match='bytes changed'):m.review_official(directory,review)


def test_successful_cache_does_not_refetch(project,monkeypatch):
    directory,ident=project
    m.acquire_official(directory,[ident])
    monkeypatch.setattr(m,'bounded_fetch',lambda *a,**kw:pytest.fail('unexpected download'))
    assert len(m.acquire_official(directory,[ident])['downloads'])==1


@pytest.mark.parametrize('ids,limit', [([],10),(['a']*4,10),(['a','a'],10),(['a'],0),(['a'],100_000_001),(['a'],True)])
def test_invalid_download_bounds_fail_before_read(ids,limit,tmp_path):
    with pytest.raises(PipelineError):m.acquire_official(tmp_path,ids,limit)


def test_symlink_output_cannot_overwrite(project,tmp_path):
    directory,ident=project
    outside=directory/'other';outside.write_bytes(b'preserve')
    (directory/(ident+'.mp4')).symlink_to(outside)
    with pytest.raises(PipelineError,match='Unsafe'):m.acquire_official(directory,[ident])
    assert outside.read_bytes()==b'preserve'


def test_only_allowlisted_hosts_are_fetched(monkeypatch):
    monkeypatch.setattr(m,'safe_url',lambda url:pytest.fail('must reject host first'))
    with pytest.raises(PipelineError,match='allowed hosts'):m.bounded_fetch('https://evil.example/x', ['example.com'],100)


def test_fetch_bounds_and_redirect_validation(monkeypatch):
    monkeypatch.setattr(m,'safe_url',lambda url:url)
    captured=[]
    class Response:
        url='https://example.com/page'; status=200; headers={'Content-Type':'text/html'}
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self,n):return b'x'*n
    class Opener:
        def open(self,*args,**kwargs):return Response()
    def opener(handler):captured.append(handler);return Opener()
    monkeypatch.setattr(m.urllib.request,'build_opener',opener)
    with pytest.raises(PipelineError,match='size limit'):m.bounded_fetch('https://example.com/page',['example.com'],10)
    with pytest.raises(PipelineError,match='allowed hosts'):
        captured[0].redirect_request(None,None,302,'',{},'https://evil.example/private.mp4')


def test_cli_routes_official_operations():
    with patch.object(m,'discover_official',return_value={}) as discover:
        assert main(['discover-official','https://example.com','out','--model','M','--media-host','cdn.example.com'])==0
        discover.assert_called_once_with('https://example.com','out','M',['cdn.example.com'])
    with patch.object(m,'acquire_official',return_value={}) as acquire:
        assert main(['acquire-official','out','--candidate','id','--max-bytes','100'])==0
        acquire.assert_called_once_with('out',['id'],100)
    with patch.object(m,'review_official',return_value={}) as review:
        assert main(['review-official','out','review.json'])==0
        review.assert_called_once_with('out','review.json')
