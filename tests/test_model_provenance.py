"""An exact model-output assertion requires original-source evidence, not keywords."""
import unittest
from real_video_agent.model_provenance import validate_model_provenance
from real_video_agent.reference_montage import build_plan
from real_video_agent.core import PipelineError

class ProvenanceTests(unittest.TestCase):
    def proof(self):
        return dict(model='Claude Fable 5.2',creator='Original creator',primary_source_url='https://example.com/original',work='Clockwork',evidence_quote='Creator states model and shows this work',evidence_source_url='https://example.com/original',reviewer='Visual review',source_video_sha256='a'*64,asset_sha256='b'*64,source_identity_reviewed=True,on_screen_result_reviewed=True,evidence_type='original-creator-demonstration',is_illustrative_substitute=False)
    def test_original_creator_attribution_accepted(self):
        proof=self.proof();self.assertIs(validate_model_provenance({'model_provenance':proof},'Claude Fable 5.2'),proof)
    def test_generic_stock_metadata_rejected(self):
        with self.assertRaises(PipelineError):validate_model_provenance({'tags':['clock','Fable 5.2']},'Claude Fable 5.2')
    def test_wrong_version_rejected(self):
        proof=self.proof();proof['model']='Claude Fable 5.1'
        with self.assertRaises(PipelineError):validate_model_provenance({'model_provenance':proof},'Claude Fable 5.2')
    def test_incomplete_or_unreviewed_evidence_rejected(self):
        for key,value in [('creator',''),('work',''),('source_video_sha256',''),('asset_sha256',''),('source_identity_reviewed',False),('on_screen_result_reviewed',False),('evidence_type','search-snippet'),('is_illustrative_substitute',True)]:
            with self.subTest(key=key):
                proof=self.proof();proof[key]=value
                with self.assertRaises(PipelineError):validate_model_provenance({'model_provenance':proof},'Claude Fable 5.2')
    def test_strict_match_mode_has_no_thematic_fallback(self):
        asset=dict(id='racing',path='/racing.mp4',concepts=['racing'],range=[0,30],credit='Fixture',source_url='https://example.com',license='user-owned',label='Racing')
        with self.assertRaisesRegex(PipelineError,'substitutes are disabled'):
            build_plan([dict(start=0,end=3,text='机械钟')],[asset],3,allow_substitutes=False)
