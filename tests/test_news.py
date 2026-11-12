import tempfile
from pathlib import Path
import unittest
from real_video_agent.news_renderer import wrap_captions, render_news
from real_video_agent.core import PipelineError, write_json

class NewsTests(unittest.TestCase):
    def test_caption_chunks_preserve_text_and_fit(self):
        text='谷歌发布 A2UI 1.0，让智能体用可交互界面回应用户。'
        chunks=wrap_captions(text)
        self.assertEqual(''.join(chunks),text)
        self.assertTrue(all(0<len(c)<=22 for c in chunks))
    def test_future_news_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            write_json(p/'news-project.json',{'usage':'private-editorial-preview','edition_date':'2026-11-12','sources':[{'id':str(i),'published_at':'2026-11-13'} for i in range(3)]})
            write_json(p/'script.json',{'sentences':[]})
            with self.assertRaisesRegex(PipelineError,'Future'):render_news(p)
    def test_single_source_news_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);write_json(p/'news-project.json',{'usage':'private-editorial-preview','sources':[{'id':'one'}]});write_json(p/'script.json',{'sentences':[]})
            with self.assertRaisesRegex(PipelineError,'three'):render_news(p)
    def test_publication_mode_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);write_json(p/'news-project.json',{'usage':'auto-publish'});write_json(p/'script.json',{'sentences':[]})
            with self.assertRaisesRegex(PipelineError,'editorial review'):render_news(p)

if __name__=='__main__':unittest.main()
