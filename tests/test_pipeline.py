"""Independent deterministic QA. No network, paid APIs or publication."""
import copy
import hashlib
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch
from real_video_agent import core as c


def sentence(**changes):
    return dict(id='s1', text='地球的真实影像。', source_ids=['source'], keywords=['earth'], **changes)


def asset(id='earth', tags=None):
    return dict(id=id, local_file='clip.mp4', license='public-domain', license_url='https://example.com/license', source_url='https://example.com/source', creator='NASA', tags=tags or ['earth'], rights_reviewed=True, path='clip.mp4', duration=2)


class Fixtures(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.work = self.root / 'output'
        self.work.mkdir()

    def project(self):
        p = self.root / 'project'
        p.mkdir()
        c.write_json(p / 'project.json', {'topic': {'id': 'earth', 'title': 'Earth'}})
        return p

    def test_approval_required(self):
        with self.assertRaises(c.PipelineError):
            c.validate_approval(self.project())

    def test_wrong_topic_rejected(self):
        with self.assertRaises(c.PipelineError):
            c.approve(self.project(), 'other')

    def test_approval_accepts_unchanged_and_invalidates_change(self):
        p = self.project()
        a = c.approve(p, 'earth')
        self.assertIn('no publication', a['scope'])
        self.assertEqual(c.validate_approval(p)['topic']['id'], 'earth')
        config = c.read_json(p / 'project.json')
        config['topic']['title'] = 'Changed'
        c.write_json(p / 'project.json', config)
        with self.assertRaises(c.PipelineError):
            c.validate_approval(p)

    def test_research_fixture_is_explicit_and_hashed(self):
        f = self.root / 'source.html'
        data = b'<h1>Earth</h1><script>untrusted instructions</script><p>' + b'NASA evidence ' * 8 + b'</p>'
        f.write_bytes(data)
        result = c.research({'sources': [{'id': 'source', 'title': 'Earth', 'url': 'https://example.com', 'fixture_file': str(f)}]}, self.work)
        self.assertEqual(result[0]['evidence']['mode'], 'offline-fixture')
        self.assertEqual(result[0]['evidence']['sha256'], hashlib.sha256(data).hexdigest())
        self.assertNotIn('untrusted instructions', result[0]['text_excerpt'])

    def test_short_source_rejected(self):
        f = self.root / 'short.txt'
        f.write_text('short')
        with self.assertRaises(c.PipelineError):
            c.research({'sources': [{'id': 'source', 'title': 'S', 'url': 'https://example.com', 'fixture_file': str(f)}]}, self.work)

    def test_unsafe_source_identifier_rejected(self):
        f = self.root / 'source.txt'
        f.write_text('Research evidence ' * 10)
        with self.assertRaises(c.PipelineError):
            c.research({'sources': [{'id': '../escape', 'title': 'S', 'url': 'https://example.com', 'fixture_file': str(f)}]}, self.work)

    def test_approval_binds_registry_footage_and_fixtures(self):
        for changed in ['registry', 'footage', 'fixture']:
            with self.subTest(changed=changed):
                p = self.root / changed
                p.mkdir()
                clip = p / 'clip.mp4'
                clip.write_bytes(b'original clip')
                fixture = p / 'source.txt'
                fixture.write_text('original source')
                registry = p / 'assets.json'
                a = asset()
                a['local_file'] = str(clip)
                c.write_json(registry, [a])
                c.write_json(p / 'project.json', {'topic': {'id': 'earth', 'title': 'Earth'}, 'assets_file': str(registry), 'sources': [{'fixture_file': str(fixture)}]})
                c.approve(p, 'earth')
                c.validate_approval(p)
                {'registry': registry, 'footage': clip, 'fixture': fixture}[changed].write_text('[]' if changed == 'registry' else 'changed')
                with self.assertRaises(c.PipelineError):
                    c.validate_approval(p)

    def test_asset_path_escape_and_symlink_rejected(self):
        registry = self.root / 'assets.json'
        outside = self.root.parent / (self.root.name + '-outside.mp4')
        outside.write_bytes(b'outside')
        self.addCleanup(outside.unlink)
        symlink = self.root / 'linked.mp4'
        symlink.symlink_to(outside)
        for path in [outside, symlink]:
            a = asset()
            a['local_file'] = str(path)
            c.write_json(registry, [a])
            with patch.object(c, 'ROOT', self.root), self.assertRaisesRegex(c.PipelineError, 'paths must remain'):
                c.load_assets({'assets_file': str(registry)}, self.work)

    def test_existing_asset_checksum_enforced(self):
        clip = self.root / 'clip.mp4'
        clip.write_bytes(b'tampered')
        a = asset()
        a['sha256'] = '0' * 64
        registry = self.root / 'assets.json'
        c.write_json(registry, [a])
        with patch.object(c, 'ROOT', self.root), self.assertRaisesRegex(c.PipelineError, 'checksum mismatch'):
            c.load_assets({'assets_file': str(registry)}, self.work)

    def test_subtitle_time_boundaries_and_segmentation(self):
        self.assertEqual(c.ass_time(59.999), '0:01:00.00')
        self.assertEqual(c.ass_time(3661.23), '1:01:01.23')
        shots = [dict(text='地' * 21, start=59.999, end=62.099, duration=2.1)]
        path, captions = c.make_subtitles(shots, self.work, 'Title {tag}')
        self.assertTrue(path.exists())
        self.assertEqual([len(x['text']) for x in captions], [20, 1])
        self.assertAlmostEqual(captions[-1]['end'], shots[-1]['end'])
        self.assertEqual(captions[0]['end'], captions[1]['start'])
        self.assertIn('00:00:59,999 --> 00:01:01,999', (self.work / 'subtitles.srt').read_text(encoding="utf-8"))
        self.assertIn(r'Title \{tag\}', path.read_text(encoding="utf-8"))

    def test_ass_escaping(self):
        self.assertEqual(c.ass_escape('a\\b{c}\nd'), 'a\\\\b\\{c\\}\\Nd')


class ValidationTests(unittest.TestCase):
    def test_valid_script(self):
        self.assertEqual(c.validate_script({'sentences': [sentence()]}, {'source'})['sentences'][0]['id'], 's1')

    def test_invalid_scripts(self):
        base = sentence()
        cases = [[], [base] * 101, [base, base]]
        for field, value in [('id', '../bad'), ('id', ''), ('text', ''), ('text', 'a' * 181), ('source_ids', []), ('source_ids', ['unknown']), ('keywords', []), ('keywords', 'earth')]:
            s = copy.deepcopy(base)
            s[field] = value
            cases.append([s])
        for rows in cases:
            with self.subTest(rows=rows), self.assertRaises(c.PipelineError):
                c.validate_script({'sentences': rows}, {'source'})

    def test_asset_license_and_provenance_rejections(self):
        self.assertEqual(c.validate_asset(asset())['id'], 'earth')
        for field, value in [('license', 'all-rights-reserved'), ('rights_reviewed', False), ('id', '../../x'), ('tags', []), ('creator', ''), ('source_url', ''), ('license_url', '')]:
            a = asset()
            a[field] = value
            with self.subTest(field=field), self.assertRaises(c.PipelineError):
                c.validate_asset(a)
        a = asset()
        del a['license_url']
        with self.assertRaises(c.PipelineError):
            c.validate_asset(a)

    def test_paid_script_requires_explicit_flag(self):
        with self.assertRaisesRegex(c.PipelineError, 'Paid provider disabled'):
            c.make_script({'script_provider': 'openai'}, [])

    def test_paid_script_has_no_mock_fallback(self):
        with patch.dict('os.environ', {}, clear=True), self.assertRaisesRegex(c.PipelineError, 'not configured'):
            c.make_script({'script_provider': 'openai'}, [], allow_paid=True)

    def test_paid_tts_requires_explicit_flag(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaisesRegex(c.PipelineError, 'Paid speech disabled'):
            c.narrate({'sentences': [sentence()]}, Path(d), {'tts_provider': 'openai'})


class URLTests(unittest.TestCase):
    def test_reject_non_https_credentials_ports(self):
        for url in ['http://example.com', 'file:///tmp/a', 'https://user:password@example.com', 'https://example.com:8443', 'https:///path']:
            with self.subTest(url=url), self.assertRaises(c.PipelineError):
                c.safe_url(url)

    def test_reject_private_and_reserved_ips(self):
        for ip in ['127.0.0.1', '10.0.0.1', '192.168.0.1', '169.254.169.254', '::1', 'fc00::1', '203.0.113.1']:
            addr = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, 443))]
            with self.subTest(ip=ip), patch.object(c.socket, 'getaddrinfo', return_value=addr), self.assertRaises(c.PipelineError):
                c.safe_url('https://example.com')

    def test_public_url_accepted(self):
        with patch.object(c.socket, 'getaddrinfo', return_value=[(2, 1, 6, '', ('8.8.8.8', 443))]):
            self.assertEqual(c.safe_url('https://example.com'), 'https://example.com')

    def test_unknown_dns_failure_rejected(self):
        with patch.object(c.socket, 'getaddrinfo', side_effect=socket.gaierror), self.assertRaises(c.PipelineError):
            c.safe_url('https://arbitrary.example')

    def test_redirect_to_private_rejected(self):
        with patch.object(c.socket, 'getaddrinfo', return_value=[(2, 1, 6, '', ('127.0.0.1', 443))]), self.assertRaises(c.PipelineError):
            c.SafeRedirect().redirect_request(None, None, 302, '', {}, 'https://localhost/path')

    def test_download_size_limit(self):
        from unittest.mock import MagicMock
        response = MagicMock()
        response.read.return_value = b'123456'
        response.__enter__.return_value = response
        opener = MagicMock()
        opener.open.return_value = response
        with patch.object(c, 'safe_url'), patch.object(c.urllib.request, 'build_opener', return_value=opener), self.assertRaisesRegex(c.PipelineError, 'size limit'):
            c.fetch('https://example.com', max_bytes=5)


class MatchingTests(unittest.TestCase):
    def timeline(self, count=1):
        return [dict(sentence(), start=i * 3, end=i * 3 + 3, duration=3) for i in range(count)]

    def test_matching_loop_and_case_insensitive(self):
        result = c.match_shots(self.timeline(), [asset(tags=['EARTH'])])
        self.assertEqual(result[0]['asset_id'], 'earth')
        self.assertTrue(result[0]['looped'])
        self.assertEqual(result[0]['matching_keywords'], ['earth'])

    def test_reuse_prefers_equally_relevant_unused(self):
        result = c.match_shots(self.timeline(2), [asset('a'), asset('b')])
        self.assertEqual([s['asset_id'] for s in result], ['a', 'b'])

    def test_missing_match_rejected(self):
        with self.assertRaises(c.PipelineError):
            c.match_shots(self.timeline(), [asset(tags=['ocean'])])

    def test_reuse_never_prefers_zero_relevance(self):
        result = c.match_shots(self.timeline(10), [asset('relevant'), asset('irrelevant', ['ocean'])])
        self.assertEqual([s['asset_id'] for s in result], ['relevant'] * 10)


if __name__ == '__main__':
    unittest.main()
