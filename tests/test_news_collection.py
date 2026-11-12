import io
import unittest
from datetime import datetime, timezone
from pathlib import Path
import tempfile
from unittest.mock import patch
from PIL import Image
from real_video_agent import news_collection as nc
from real_video_agent.core import PipelineError

NOW = datetime(2026, 11, 12, 12, tzinfo=timezone.utc)
URL = 'https://official.example/news/item'
HTML = '''<title>News</title><meta property="article:published_time" content="2026-11-12T08:00:00Z"><meta property="og:image" content="/hero.png"><img src="//cdn.example/photo.jpg" alt="product"><img src="/logo.png"><video src="/demo.mp4"></video><script type="application/ld+json">{"@type":"NewsArticle","headline":"Launch","datePublished":"2026-11-12T08:00:00Z","image":{"url":"/diagram.png"}}</script>'''
def fetched(url, **kw):
    return HTML.encode(), {'final_url': url, 'url': url, 'retrieved_at': NOW.isoformat()}

class CollectionTests(unittest.TestCase):
    def collect(self, html=HTML):
        with patch.object(nc, 'fetch', lambda url, **kw: (html.encode(), {'final_url': url})):
            return nc.collect([{'url': URL, 'mode': 'article'}], now=NOW)

    def test_metadata_and_binding(self):
        article = self.collect()['articles'][0]
        self.assertEqual(article['title'], 'Launch')
        self.assertEqual(article['publication_evidence']['value'], '2026-11-12T08:00:00Z')
        self.assertFalse(article['selected'])
        self.assertTrue(all(x['source_url'] == URL and x['rights'] == 'unknown' for x in article['media']))

    def test_media_resolution_and_filter(self):
        media = nc.extract_media(HTML, URL)
        urls = {x['url'] for x in media}
        self.assertIn('https://official.example/hero.png', urls)
        self.assertIn('https://cdn.example/photo.jpg', urls)
        self.assertIn('https://official.example/diagram.png', urls)
        self.assertNotIn('https://official.example/logo.png', urls)

    def test_unverified_modified_and_future(self):
        for html in ('<title>x</title>', '<title>x</title><meta property="article:modified_time" content="2026-11-12T08:00:00Z">'):
            self.assertFalse(self.collect(html)['articles'])
            self.assertTrue(self.collect(html)['errors'])
        self.assertEqual(self.collect(HTML.replace('2026-11-12', '2026-11-13'))['rejected'][0]['reason'], 'future')
        self.assertEqual(self.collect(HTML.replace('2026-11-12', '2026-11-09'))['rejected'][0]['reason'], 'stale')

    def test_conflicting_dates(self):
        result = self.collect(HTML.replace('"datePublished":"2026-11-12', '"datePublished":"2026-11-11'))
        self.assertIn('Conflicting', result['errors'][0]['error'])

    def test_feed(self):
        xml = b'<rss><channel><item><title>X</title><link>https://official.example/news/item</link><pubDate>Thu, 12 Nov 2026 08:00:00 GMT</pubDate></item></channel></rss>'
        with patch.object(nc, 'fetch', side_effect=lambda url, **kw: (xml if url.endswith('/feed') else b'<title>X</title>', {'final_url': url})):
            result = nc.collect([{'url': 'https://official.example/feed'}], now=NOW)
        self.assertEqual(len(result['articles']), 1)
        self.assertEqual(result['articles'][0]['publication_evidence']['field'], 'feed:pubDate/published')

    def test_home_and_host_boundary(self):
        with patch.object(nc, 'fetch', side_effect=lambda url, **kw: ((b'<a href="/news/item">x</a><a href="https://evil.example/">y</a>' if url.endswith('/home') else HTML.encode()), {'final_url': url})) as fetch:
            result = nc.collect([{'url': 'https://official.example/home', 'mode': 'home'}], now=NOW)
            self.assertEqual(fetch.call_count, 2)
        self.assertEqual(len(result['articles']), 1)

    def test_denial_is_explicit(self):
        with patch.object(nc, 'fetch', side_effect=PipelineError('403 access denied')):
            result = nc.collect([{'url': URL, 'mode': 'article'}], now=NOW)
        self.assertIn('403', result['errors'][0]['error'])

    def test_date_precision(self):
        self.assertIsNone(nc.published('2026-11-12T09:00:00'))
        self.assertEqual(nc.published('2026-11-12')[1], 'day')

    def test_download_review_and_magic(self):
        entry = nc.extract_media(HTML, URL)[0]
        review = {'entry_sha256': nc.digest(entry), 'editorial_approved': True, 'reviewer': 'editor', 'scope': 'download-local-preview', 'url': entry['url'], 'source_url': URL}
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(nc, 'fetch') as f:
                with self.assertRaises(PipelineError): nc.download_approved(entry, {}, tmp)
                f.assert_not_called()
            with patch.object(nc, 'fetch', return_value=(b'<html>blocked', {})):
                with self.assertRaises(PipelineError): nc.download_approved(entry, review, tmp)
            b = io.BytesIO(); Image.new('RGB', (320, 180)).save(b, format='PNG')
            with patch.object(nc, 'fetch', return_value=(b.getvalue(), {'final_url': entry['url']})):
                result = nc.download_approved(entry, review, tmp)
                self.assertTrue(Path(result['local_file']).exists())
                self.assertFalse(result['publication_authorized'])
                altered = dict(entry, rights='CC0')
                with self.assertRaises(PipelineError): nc.download_approved(altered, review, tmp)

if __name__ == '__main__': unittest.main()
