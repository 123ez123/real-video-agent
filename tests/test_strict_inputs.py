import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from real_video_agent import core as c

class StrictInputTests(unittest.TestCase):
    def asset(self):
        return dict(id='sample', local_file='clip.mp4', license='public-domain',license_url='https://example.com/license',source_url='https://example.com/source',creator='NASA',tags=['earth'],rights_reviewed=True)

    def test_rights_approval_must_be_boolean_true(self):
        for value in ['true','false',1,None,False]:
            a=self.asset();a['rights_reviewed']=value
            with self.subTest(value=value), self.assertRaises(c.PipelineError): c.validate_asset(a)

    def test_tags_must_be_nonempty_strings(self):
        for value in [[],[1],[''],'earth']:
            a=self.asset();a['tags']=value
            with self.subTest(value=value), self.assertRaises(c.PipelineError): c.validate_asset(a)

    def test_keywords_must_be_nonempty_strings(self):
        for value in [[],[1],[''],'earth']:
            s=dict(id='s1',text='地球',source_ids=['src'],keywords=value)
            with self.subTest(value=value), self.assertRaises(c.PipelineError):c.validate_script({'sentences':[s]},{'src'})

    def test_duplicate_asset_ids_rejected(self):
        with tempfile.TemporaryDirectory() as d, patch.object(c,'probe',return_value={'format':{'duration':'1'},'streams':[{'codec_type':'video'}]}):
            root=Path(d);(root/'clip.mp4').write_bytes(b'clip');a=self.asset()
            c.write_json(root/'assets.json',[a,a])
            with patch.object(c,'ROOT',root),self.assertRaisesRegex(c.PipelineError,'Duplicate'):
                c.load_assets({'assets_file':'assets.json'},root)

    def test_download_hash_checked_before_writing(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);a=self.asset();a.update(download_url='https://example.com/video.mp4',sha256='0'*64)
            c.write_json(root/'assets.json',[a])
            with patch.object(c,'ROOT',root),patch.object(c,'fetch',return_value=(b'wrong payload',{})),self.assertRaisesRegex(c.PipelineError,'checksum mismatch'):
                c.load_assets({'assets_file':'assets.json'},root)
            self.assertFalse((root/'clip.mp4').exists())

    def test_original_source_hash_checked_before_derivation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);a=self.asset();a.update(download_url='https://example.com/video.mp4',source_start_seconds=0,source_end_seconds=2,source_sha256='0'*64)
            c.write_json(root/'assets.json',[a])
            with patch.object(c,'ROOT',root),patch.object(c,'fetch',return_value=(b'wrong payload',{})),self.assertRaisesRegex(c.PipelineError,'checksum mismatch'):
                c.load_assets({'assets_file':'assets.json'},root)
            self.assertFalse((root/'clip.mp4').exists())

if __name__=='__main__':unittest.main()
