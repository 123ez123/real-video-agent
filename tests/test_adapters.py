"""Contract fixtures only: no running VideoSeek model/server is claimed."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from real_video_agent.adapters import VideoSeekClient, normalize_videoseek_hits, rights_filter_hits
from real_video_agent.core import PipelineError, write_json, read_json
from real_video_agent.cli import init_project

class AdapterTests(unittest.TestCase):
    def test_documented_hit_fields(self):
        hit = normalize_videoseek_hits({'hits': [{'video_path': 'D:/lib/ep01.mp4', 'start_sec': 619.5, 'end_sec': 625.5, 'score': .87}]})[0]
        self.assertEqual(hit['video_path'], 'D:/lib/ep01.mp4')
        self.assertEqual(hit['duration'], 6)

    def test_invalid_ranges_and_nonfinite_scores(self):
        for start, end, score in [(0, 0, .5), (4, 3, .5), (-1, 2, .5), (0, 2, float('nan')), (0, float('inf'), .5)]:
            with self.subTest(start=start,end=end,score=score), self.assertRaises(PipelineError):
                normalize_videoseek_hits({'hits': [{'video_path':'a.mp4','start_sec':start,'end_sec':end,'score':score}]})

    def test_wrong_field_names_rejected(self):
        with self.assertRaises(PipelineError):
            normalize_videoseek_hits({'hits':[{'video_path':'a','start':0,'end':1,'score':1}]})

    def test_remote_api_rejected(self):
        for url in ['https://external.example/api', 'http://10.0.0.1:8765', 'http://user:pass@localhost:8765']:
            with self.assertRaises(PipelineError):
                VideoSeekClient(url)

    def test_not_ready_is_not_success(self):
        client=VideoSeekClient()
        with patch.object(client,'request',return_value={'index_ready':False}), self.assertRaises(PipelineError):
            client.search('地球')

    def test_ready_search_uses_real_contract(self):
        client=VideoSeekClient()
        with patch.object(client,'request',side_effect=[{'index_ready':True},{'hits':[]}]) as request:
            self.assertEqual(client.search('地球'),[])
            self.assertEqual(request.call_args.args[1]['query_type'],'text')
            self.assertEqual(request.call_args.args[1]['mode'],'chunk')

    def test_relevance_does_not_grant_rights(self):
        assets=[dict(id='one',local_file='a.mp4',license='public-domain',license_url='https://example.com/license',source_url='https://example.com/source',creator='NASA',tags=['earth'],rights_reviewed=True)]
        hits=[dict(video_path='a.mp4',source_start=0,source_end=1),dict(video_path='unlicensed.mp4',source_start=0,source_end=1)]
        result=rights_filter_hits(hits,assets)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]['asset_id'],'one')

class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        write_json(self.root/'topics.json',{'topics':[{'id':'topic1','title':'Earth','url':'https://example.com/earth'}]})
        write_json(self.root/'assets.json',[])
        write_json(self.root/'script.json',{'sentences':[{'id':'s1','text':'地球','source_ids':['source1'],'keywords':['earth']}]})

    def test_selected_topic_creates_unapproved_project(self):
        result=init_project(self.root/'project',self.root/'topics.json','topic1',self.root/'assets.json',self.root/'script.json')
        self.assertEqual(result['status'],'waiting_for_topic_approval')
        self.assertFalse((self.root/'project/approval.json').exists())
        c=read_json(self.root/'project/project.json')
        self.assertEqual(c['sources'][0]['id'],'source1')
        self.assertEqual(c['script_provider'],'reviewed-file')

    def test_missing_topic_rejected(self):
        with self.assertRaises(PipelineError):
            init_project(self.root/'project',self.root/'topics.json','missing',self.root/'assets.json',self.root/'script.json')

    def test_existing_project_not_overwritten(self):
        kwargs=dict(project=self.root/'project',topics_file=self.root/'topics.json',topic_id='topic1',assets_file=self.root/'assets.json',script_file=self.root/'script.json')
        init_project(**kwargs)
        with self.assertRaises(PipelineError):init_project(**kwargs)

if __name__=='__main__': unittest.main()
