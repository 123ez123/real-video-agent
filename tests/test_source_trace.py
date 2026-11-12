import copy,json,unittest
from real_video_agent.source_trace import parse_player,verify_identity
from real_video_agent.core import PipelineError

class SourceTraceTests(unittest.TestCase):
    def player(self):
        return {'videoDetails':{'videoId':'OpqQAXRr0t0','author':'Can It Code?','title':'Fable 5.2 is An Absolute Monster','shortDescription':'Clockwork in Blender. Neon Cube in Godot. Formula racing. Old comparison: Fable 5.1.','lengthSeconds':'433'},'playabilityStatus':{'status':'OK'},'streamingData':{'serverAbrStreamingUrl':'https://example.com/temporary?secret=do-not-log','adaptiveFormats':[{'itag':137,'mimeType':'video/mp4','url':'https://example.com/signed?secret=do-not-log'}]}}
    def verify(self,p):return verify_identity(p,'OpqQAXRr0t0','Claude Fable 5.2','Can It Code?',{'Clockwork':['Clockwork'],'Neon Cube':['Neon Cube'],'Formula':['Formula']})
    def test_balanced_player_json_is_extracted(self):
        p=self.player();p['videoDetails']['shortDescription']='A brace } inside a string';self.assertEqual(parse_player('<script>var ytInitialPlayerResponse = '+json.dumps(p)+';</script>'),p)
    def test_nested_player_json_form(self):
        p=self.player();self.assertEqual(parse_player('{"ytInitialPlayerResponse": '+json.dumps(p)+'}'),p)
    def test_invalid_or_missing_public_metadata_is_explicit(self):
        for page in ['Site Unavailable','ytInitialPlayerResponse = not-json','ytInitialPlayerResponse = []']:
            with self.subTest(page=page),self.assertRaises(PipelineError):parse_player(page)
    def test_exact_source_identity_has_honest_boundaries(self):
        r=self.verify(self.player());self.assertTrue(r['source_identity_verified']);self.assertFalse(r['on_screen_model_verified']);self.assertFalse(r['rights_cleared']);self.assertFalse(r['independent_media_downloaded']);self.assertTrue(r['sabr_present']);self.assertNotIn('secret',json.dumps(r))
    def test_old_episode_not_qualified_by_comparison_description(self):
        p=self.player();p['videoDetails']['title']='Fable 5.1 tests';p['videoDetails']['shortDescription']+=' New episode Fable 5.2.'
        with self.assertRaises(PipelineError):self.verify(p)
    def test_prefix_version_is_not_exact_match(self):
        p=self.player();p['videoDetails']['title']='Fable 5.20 tests'
        with self.assertRaises(PipelineError):self.verify(p)
    def test_other_video_or_creator_is_not_original(self):
        for key,value in [('videoId','wrongvideo1'),('author','reposter')]:
            p=self.player();p['videoDetails'][key]=value
            with self.subTest(key=key),self.assertRaises(PipelineError):self.verify(p)
    def test_missing_work_blocks_qualification(self):
        p=self.player();p['videoDetails']['shortDescription']='Clockwork and Formula only'
        with self.assertRaises(PipelineError):self.verify(p)
