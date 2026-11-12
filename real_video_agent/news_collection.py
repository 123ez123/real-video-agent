"""Bounded official-source discovery. Untrusted page content is data, never code."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import tempfile
from urllib.parse import urljoin, urlparse
import xml.etree.ElementTree as ET

from .core import PipelineError, fetch, probe, write_json


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def public_https_shape(url):
    p = urlparse(url)
    return p.scheme == 'https' and bool(p.hostname) and not p.username and not p.password and p.port in (None, 443)


def resolved(base, url):
    url = urljoin(base, str(url).strip())
    return url if public_https_shape(url) else None


def published(raw):
    """Only explicit publication fields. A date-only value has day precision."""
    if not isinstance(raw, str):
        return None
    try:
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw.strip()):
            return datetime.fromisoformat(raw.strip()).replace(tzinfo=timezone.utc), 'day'
        try:
            dt = datetime.fromisoformat(raw.strip().replace('Z', '+00:00'))
        except ValueError:
            dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            return None
        return dt.astimezone(timezone.utc), 'instant'
    except (ValueError, TypeError, OverflowError):
        return None


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta, self.links, self.media, self.ld = {}, [], [], []
        self.title, self._title, self._json, self._buf = '', False, False, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'meta':
            self.meta.setdefault(a.get('property', a.get('name', '')).lower(), a.get('content', ''))
        if tag == 'a' and a.get('href'):
            self.links.append(a['href'])
        if tag in ('img', 'video', 'source'):
            for key in ('src', 'data-src', 'poster'):
                if a.get(key):
                    self.media.append((a[key], 'image' if key == 'poster' or tag == 'img' else 'unknown', a.get('alt', ''), tag + '.' + key))
            for chunk in a.get('srcset', '').split(','):
                if chunk.strip():
                    self.media.append((chunk.strip().split()[0], 'image', a.get('alt', ''), tag + '.srcset'))
        if tag == 'title':
            self._title = True
        if tag == 'script' and a.get('type', '').lower() == 'application/ld+json':
            self._json, self._buf = True, []

    def handle_data(self, data):
        if self._title:
            self.title += data
        if self._json:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if tag == 'title':
            self._title = False
        if tag == 'script' and self._json:
            try:
                self.ld.append(json.loads(''.join(self._buf)))
            except ValueError:
                pass
            self._json = False


def objects(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from objects(child)


def article_metadata(page):
    title = page.meta.get('og:title') or page.title.strip()
    description = page.meta.get('og:description') or page.meta.get('description', '')
    dates = [(page.meta[k], 'meta:' + k) for k in ('article:published_time', 'datepublished', 'pubdate') if page.meta.get(k)]
    for obj in objects(page.ld):
        types = obj.get('@type', [])
        types = [types] if isinstance(types, str) else types
        if any(t in ('Article', 'NewsArticle', 'BlogPosting', 'TechArticle') for t in types):
            title = obj.get('headline') or title
            description = obj.get('description') or description
            if obj.get('datePublished'):
                dates.append((obj['datePublished'], 'jsonld:datePublished'))
    return title, description, dates


def extract_media(html, source_url):
    page = Page(); page.feed(html)
    candidates = list(page.media)
    for k in ('og:image', 'og:image:secure_url', 'twitter:image', 'og:video', 'og:video:secure_url'):
        if page.meta.get(k):
            candidates.append((page.meta[k], 'video' if 'video' in k else 'image', '', 'meta:' + k))
    for obj in objects(page.ld):
        for key in ('image', 'thumbnailUrl', 'contentUrl'):
            values = obj.get(key, [])
            values = values if isinstance(values, list) else [values]
            for value in values:
                if isinstance(value, dict):
                    value = value.get('url', value.get('contentUrl'))
                if isinstance(value, str):
                    candidates.append((value, 'unknown', '', 'jsonld:' + key))
    result = {}
    for raw, kind, alt, evidence in candidates:
        url = resolved(source_url, raw)
        if not url:
            continue
        if re.search(r'(?:logo|favicon|tracking|pixel|avatar|sprite|newsletter|cookie|banner)', url + ' ' + alt, re.I):
            continue
        score = 80 if evidence.startswith(('meta:', 'jsonld:')) else 50
        entry = {'url': url, 'source_url': source_url, 'kind': kind, 'alt': alt,
                 'evidence': evidence, 'score': score, 'rights': 'unknown', 'editorial_approved': False}
        entry['id'] = digest({'url': url, 'source_url': source_url})[:20]
        if url not in result or score > result[url]['score']:
            result[url] = entry
    return sorted(result.values(), key=lambda x: (-x['score'], x['url']))[:100]


def feed_entries(data, base):
    try:
        tree = ET.fromstring(data)
    except ET.ParseError:
        return []
    entries = []
    for el in tree.iter():
        if el.tag.rsplit('}', 1)[-1] not in ('item', 'entry'):
            continue
        fields = {}
        for child in el:
            key = child.tag.rsplit('}', 1)[-1]
            if key == 'link' and child.get('rel', 'alternate') != 'alternate':
                continue
            fields.setdefault(key, child.get('href') or ''.join(child.itertext()).strip())
        url = resolved(base, fields.get('link', ''))
        if url:
            entries.append({'url': url, 'title': fields.get('title'), 'date': fields.get('pubDate') or fields.get('published'), 'date_field': 'feed:pubDate/published'})
    return entries


def collect(sources, *, now=None, max_age_days=1, max_articles=20):
    """Each spec: url, allowed_hosts (explicit official hosts), mode feed/home/article."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or not 0 < max_age_days <= 365 or not 1 <= max_articles <= 100:
        raise PipelineError('Invalid collection bounds or naive clock')
    report = {'collected_at': now.isoformat(), 'max_age_days': max_age_days, 'articles': [], 'rejected': [], 'errors': []}
    seen = set()
    for spec in sources:
        origin = spec['url']; hosts = set(spec.get('allowed_hosts', [urlparse(origin).hostname]))
        def allowed(url):
            return public_https_shape(url) and urlparse(url).hostname in hosts
        try:
            if not allowed(origin):
                raise PipelineError('Source outside configured official hosts')
            raw, provenance = fetch(origin, max_bytes=4_000_000)
            if not allowed(provenance['final_url']):
                raise PipelineError('Source redirect outside official hosts')
            mode = spec.get('mode', 'feed')
            if mode == 'article':
                entries = [{'url': origin}]
            elif mode == 'feed':
                entries = feed_entries(raw, provenance['final_url'])
            elif mode == 'home':
                p = Page(); p.feed(raw.decode('utf-8', 'replace'))
                entries = [{'url': u} for u in dict.fromkeys(resolved(provenance['final_url'], x) for x in p.links) if u and allowed(u) and u != origin]
            else:
                raise PipelineError('mode must be feed, home, or article')
            if not entries:
                raise PipelineError('No usable source entries; HTML/API access may be unavailable')
            attempted = 0
            for item in entries:
                url = item['url']
                if url in seen or not allowed(url):
                    continue
                if attempted >= max_articles:
                    break
                seen.add(url); attempted += 1
                try:
                    data, evidence = (raw, provenance) if url == origin else fetch(url, max_bytes=4_000_000)
                    if not allowed(evidence['final_url']):
                        raise PipelineError('Article redirect outside official hosts')
                    page = Page(); page.feed(data.decode('utf-8', 'replace'))
                    title, description, dates = article_metadata(page)
                    if item.get('date'):
                        dates.append((item['date'], item['date_field']))
                    parsed = [(published(d), d, field) for d, field in dates]
                    valid = [x for x in parsed if x[0]]
                    if not valid:
                        raise PipelineError('No verifiable explicit publication date')
                    if len({x[0][0].date() for x in valid}) > 1:
                        raise PipelineError('Conflicting publication dates require review')
                    (dt, precision), value, field = valid[0]
                    future = dt.date() > now.date() if precision == 'day' else dt > now
                    old = dt.date() < (now - timedelta(days=max_age_days)).date() if precision == 'day' else dt < now - timedelta(days=max_age_days)
                    if future or old:
                        report['rejected'].append({'url': url, 'reason': 'future' if future else 'stale', 'published': value}); continue
                    if not title:
                        raise PipelineError('Missing article title')
                    report['articles'].append({'id': digest(url)[:20], 'url': url, 'title': title,
                        'description': description, 'published_at': dt.isoformat(), 'date_precision': precision,
                        'publication_evidence': {'field': field, 'value': value}, 'fetch_evidence': evidence,
                        'media': extract_media(data.decode('utf-8', 'replace'), evidence['final_url']), 'selected': False})
                except Exception as exc:
                    report['errors'].append({'url': url, 'error': str(exc)})
        except Exception as exc:
            report['errors'].append({'url': origin, 'error': str(exc)})
    return report


def download_approved(entry, review, directory, *, max_bytes=20_000_000):
    """Review must bind the complete extracted entry, URL, article, and explicit scope."""
    if not 0 < max_bytes <= 50_000_000:
        raise PipelineError('Invalid media download bound')
    if (review.get('entry_sha256') != digest(entry) or review.get('editorial_approved') is not True
            or review.get('scope') != 'download-local-preview' or not review.get('reviewer')
            or review.get('url') != entry.get('url') or review.get('source_url') != entry.get('source_url')):
        raise PipelineError('Exact reviewed media entry and local-preview scope required')
    data, evidence = fetch(entry['url'], max_bytes=max_bytes)
    image_magic = data.startswith((b'\xff\xd8\xff', b'\x89PNG\r\n\x1a\n', b'GIF87a', b'GIF89a')) or (data[:4] == b'RIFF' and data[8:12] == b'WEBP')
    video_magic = data[4:8] == b'ftyp' or data[:4] == b'\x1aE\xdf\xa3'
    if not image_magic and not video_magic:
        raise PipelineError('Unsupported media magic (HTML, SVG and playlists rejected)')
    directory = Path(directory); directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        path = Path(tmp) / 'candidate'; path.write_bytes(data)
        if image_magic:
            try:
                from PIL import Image
                with Image.open(path) as im:
                    width, height = im.size
                    if width < 160 or height < 90 or width * height > 40_000_000:
                        raise PipelineError('Image dimensions outside editorial bounds')
                    ext = {'JPEG': '.jpg', 'PNG': '.png', 'GIF': '.gif', 'WEBP': '.webp'}[im.format]
                    im.verify()
            except ImportError as exc:
                raise PipelineError('Pillow required for image validation') from exc
        else:
            info = probe(path)
            streams = [s for s in info['streams'] if s.get('codec_type') == 'video']
            if not streams or not 0 < float(info['format']['duration']) <= 600:
                raise PipelineError('Invalid or excessive video duration')
            width, height = streams[0]['width'], streams[0]['height']
            if width < 160 or height < 90 or width * height > 40_000_000:
                raise PipelineError('Video dimensions outside editorial bounds')
            ext = '.mp4' if data[4:8] == b'ftyp' else '.webm'
        sha = hashlib.sha256(data).hexdigest(); target = directory / (sha + ext)
        if not target.exists():
            path.replace(target)
    return {'local_file': str(target), 'sha256': sha, 'width': width, 'height': height,
            'rights': entry.get('rights', 'unknown'), 'source_url': entry['source_url'], 'fetch_evidence': evidence,
            'review': review, 'publication_authorized': False}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('sources', help='JSON list of official source specs')
    ap.add_argument('--output', required=True)
    ap.add_argument('--max-age-days', type=int, default=1)
    ap.add_argument('--max-articles', type=int, default=20)
    args = ap.parse_args()
    result = collect(json.loads(Path(args.sources).read_text()), max_age_days=args.max_age_days, max_articles=args.max_articles)
    write_json(args.output, result)
    print(json.dumps({'articles': len(result['articles']), 'rejected': len(result['rejected']), 'errors': result['errors']}))


if __name__ == '__main__':
    main()
