import json
from pathlib import Path
from unittest.mock import patch
import pytest
from real_video_agent.core import PipelineError
from real_video_agent.model_provenance import validate_model_provenance
from real_video_agent.reference_montage import reusable_shot
from real_video_agent.cli import main


def proof():
    return dict(model='PAN2', creator='Creator', primary_source_url='https://example.com/demo',
                work='Demo', evidence_quote='Creator attribution', evidence_source_url='https://example.com/demo',
                reviewer='Reviewer', source_video_sha256='a'*64, asset_sha256='b'*64,
                source_identity_reviewed=True, on_screen_result_reviewed=True,
                evidence_type='original-creator-demonstration', is_illustrative_substitute=False)


@pytest.mark.parametrize('key,value', [('asset_sha256','not-a-hash'), ('source_video_sha256','g'*64),
    ('primary_source_url','javascript:alert(1)'), ('evidence_source_url','https://user:secret@example.com'),
    ('evidence_source_url','https://example.com:bad')])
def test_invalid_provenance_is_rejected(key,value):
    p=proof(); p[key]=value
    with pytest.raises(PipelineError): validate_model_provenance({'model_provenance':p},'PAN2')


@pytest.mark.parametrize('value', [None, [], 'claim'])
def test_provenance_needs_object(value):
    with pytest.raises(PipelineError): validate_model_provenance({'model_provenance':value},'PAN2')


def test_shot_cache_is_bound_to_source_bytes(tmp_path):
    target=tmp_path/'shot.mp4'; target.write_bytes(b'fixture')
    current=dict(asset_id='demo', asset_sha256='a'*64, path='/demo.mp4', source_start=0,source_end=2,start=0,end=2)
    assert reusable_shot(current,current,target)
    assert not reusable_shot({**current,'asset_sha256':'b'*64},current,target)
    old=dict(current);old.pop('asset_sha256')
    assert not reusable_shot(old,current,target)


def test_provenance_cli_validates_records(tmp_path):
    path=tmp_path/'assets.json';path.write_text(json.dumps({'assets':[{'model_provenance':proof()}]}))
    assert main(['validate-provenance',str(path),'--model','PAN2'])==0
    assert main(['validate-provenance',str(path),'--model','PAN1'])==1


def test_cli_routes_acquisition():
    with patch('real_video_agent.footage_acquire.acquire',return_value={}) as acquire:
        assert main(['acquire-footage','search.json','out','--per-concept','2'])==0
        acquire.assert_called_once_with('search.json','out',per_concept=2,known_assets=None)
