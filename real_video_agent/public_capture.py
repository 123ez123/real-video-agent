"""Capture a public HTTPS page in an isolated, logged-out headless Chrome.

Uses Chrome's documented DevTools protocol; never attaches to a user's browser,
imports cookies, disables certificate checks or solves authentication challenges.
"""
from __future__ import annotations

import argparse
import base64
import ipaddress
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time
from urllib.parse import urlsplit

from . import automation as a
from .background_worker import _ProcessTree

PRIVATE_NETWORKS = [ipaddress.ip_network(v) for v in ('10.0.0.0/8', '172.16.0.0/12',
                    '192.168.0.0/16', 'fc00::/7')]
WALL_TITLES = ('just a moment', 'access denied', 'verify you are human', 'robot check',
               'security check', 'attention required', 'sign in to continue', '登录后查看',
               'prove your humanity')

# Fixed, read-only DOM inspection: no caller-provided script, clicks, frame
# traversal or script-source inference. Open shadow roots are ordinary DOM.
DOM_LINKS_EXPRESSION = r"""(() => {
  const anchors = [], media = [], roots = [document], seenRoots = new Set();
  const seenAnchors = new Set(), seenMedia = new Set();
  let nodes = 0, truncated = false, anchorsTruncated = false, mediaTruncated = false;
  const httpURL = (raw, base) => {
    if (!raw || typeof raw !== 'string') return null;
    try {
      const u = new URL(raw, base || document.baseURI);
      return (u.protocol === 'https:' || u.protocol === 'http:') && !u.username && !u.password ? u.href : null;
    } catch (_) { return null; }
  };
  const addMedia = (element, tag, attribute, raw) => {
    const url = httpURL(raw, element.baseURI);
    const key = tag + '\n' + attribute + '\n' + url;
    if (!url || seenMedia.has(key)) return;
    seenMedia.add(key);
    if (media.length >= 100) { mediaTruncated = true; return; }
    media.push({tag, attribute, url});
  };
  for (let r = 0; r < roots.length; r++) {
    const root = roots[r];
    if (seenRoots.has(root)) continue;
    seenRoots.add(root);
    for (const element of root.querySelectorAll('*')) {
      if (++nodes > 20000) { truncated = true; break; }
      if (element.shadowRoot) roots.push(element.shadowRoot);
      const tag = (element.tagName || '').toLowerCase();
      if (tag === 'a') {
        const url = httpURL(element.getAttribute('href'), element.baseURI);
        if (url && !seenAnchors.has(url)) {
          seenAnchors.add(url);
          if (anchors.length >= 400) anchorsTruncated = true;
          else anchors.push({tag, attribute:'href', url, text:(element.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 160)});
        }
      }
      if (tag === 'video') addMedia(element, tag, 'currentSrc', element.currentSrc);
      if (tag === 'video' || tag === 'source' || tag === 'iframe')
        addMedia(element, tag, 'src', element.getAttribute('src'));
    }
    if (truncated) break;
  }
  return JSON.stringify({anchors, media, limits:{anchors:400, media:100, nodes:20000},
    truncated:{nodes:truncated, anchors:anchorsTruncated, media:mediaTruncated},
    open_shadow_roots:Math.max(0, seenRoots.size - 1)});
})()"""


def public_url(url, *, resolve=True):
    parsed = urlsplit(url)
    host = parsed.hostname or ''
    if (parsed.scheme != 'https' or not host or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or host.lower() == 'localhost'
            or host.lower().endswith(('.localhost', '.local', '.internal', '.lan'))):
        raise ValueError('Only public HTTPS pages without credentials are supported')
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not literal.is_global:
            raise ValueError('Private or special address literals are not public pages')
    elif '.' not in host:
        raise ValueError('A public fully qualified hostname is required')
    if resolve:
        addresses = {row[4][0] for row in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
        for text in addresses:
            address = ipaddress.ip_address(text)
            if (address.is_loopback or address.is_link_local or address.is_multicast or address.is_unspecified
                    or any(address in network for network in PRIVATE_NETWORKS)):
                raise ValueError('Page resolves to a local/private network')
        # Some configured system proxies use 198.18/15 fake-IP routing for public
        # DNS names. Preserve that network configuration; direct special IP URLs
        # remain forbidden and this is not claimed to be the origin server IP.
    return url


def browser_executable(configured=None):
    candidates = [configured] if configured else []
    candidates += [shutil.which(name) for name in ('google-chrome', 'chromium', 'chromium-browser', 'chrome', 'msedge')]
    candidates += [r'C:\Program Files\Google\Chrome\Application\chrome.exe',
                   r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
                   '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
                   '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge']
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate).resolve()
    raise FileNotFoundError('Install Chrome/Chromium/Edge or configure its executable path')


def access_status(http_status, title, body):
    text = (title or '').strip().lower()
    body_text = ' '.join((body or '').lower().split())
    if http_status in (401, 403, 407, 429):
        return 'access_restricted'
    if http_status is None or http_status >= 400:
        return 'http_error'
    if any(marker in text for marker in WALL_TITLES):
        return 'access_challenge'
    if text in ('sign in', 'log in', 'login', '登录') or text.startswith(('sign in -', 'sign in –', 'login |')):
        return 'access_challenge'
    # Reddit's CAPTCHA currently returns HTTP 200. Match its leading challenge
    # heading plus instruction, not incidental quotes in a substantive article.
    if body_text.startswith('prove your humanity') and 'complete the challenge below' in body_text:
        return 'access_challenge'
    if any(marker in (body or '').lower() for marker in (
            'checking your browser before accessing', 'sign in to confirm you’re not a bot',
            'sign in to confirm you\'re not a bot', 'unusual traffic from your computer network')):
        return 'access_challenge'
    if not (body or '').strip():
        return 'empty_page'
    return 'captured_pending_visual_review'


class _CDP:
    def __init__(self, websocket, deadline):
        self.websocket = websocket; self.deadline = deadline; self.sequence = 0
        self.session = None; self.loaded = False; self.documents = []; self.blocked = []

    def send(self, method, params=None, *, session=True):
        self.sequence += 1
        packet = {'id': self.sequence, 'method': method, 'params': params or {}}
        if session and self.session:
            packet['sessionId'] = self.session
        self.websocket.send(json.dumps(packet))
        return self.sequence

    def receive(self):
        remaining = self.deadline-time.monotonic()
        if remaining <= 0:
            raise TimeoutError('Public page capture deadline reached')
        message = json.loads(self.websocket.recv(timeout=remaining))
        method = message.get('method'); params = message.get('params', {})
        if method == 'Fetch.requestPaused':
            url = params['request']['url']
            try:
                public_url(url)
            except (OSError, ValueError):
                self.blocked.append(url)
                self.send('Fetch.failRequest', {'requestId': params['requestId'], 'errorReason': 'BlockedByClient'})
            else:
                self.send('Fetch.continueRequest', {'requestId': params['requestId']})
        elif method == 'Page.loadEventFired':
            self.loaded = True
        elif method == 'Network.responseReceived' and params.get('type') == 'Document':
            response = params['response']
            self.documents.append({'url': response['url'], 'status': response['status'],
                                   'mime_type': response.get('mimeType'), 'frame_id': params.get('frameId')})
        return message

    def call(self, method, params=None, *, session=True):
        identifier = self.send(method, params, session=session)
        while True:
            message = self.receive()
            if message.get('id') == identifier:
                if 'error' in message:
                    raise ValueError(f'Browser protocol {method} failed: {message["error"].get("message", "unknown")}')
                return message.get('result', {})


def capture(url, output, *, executable=None, width=1280, height=720, timeout_seconds=45):
    public_url(url)
    if type(width) is not int or type(height) is not int or not 320 <= width <= 3840 or not 240 <= height <= 2160:
        raise ValueError('Viewport must be within 320x240 and 3840x2160')
    if type(timeout_seconds) not in (int, float) or not 5 <= timeout_seconds <= 120:
        raise ValueError('Capture timeout must be 5..120 seconds')
    from websockets.sync.client import connect
    from websockets.exceptions import WebSocketException
    browser = browser_executable(executable)
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)  # Never overwrite earlier source evidence.
    profile = output/'browser-profile'; profile.mkdir()
    report = dict(schema='public-headless-capture/v1', requested_url=url, captured_at=a.now(),
                  viewport={'width': width, 'height': height, 'device_scale_factor': 1},
                  browser='isolated headless Chrome/Chromium', authenticated=False,
                  tls_verification=True, success=False, status='started')
    deadline = time.monotonic()+timeout_seconds; tree = _ProcessTree()
    try:
        args = [str(browser), '--headless=new', '--no-first-run', '--no-default-browser-check',
                '--disable-background-networking', '--disable-extensions', '--disable-sync',
                '--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1',
                f'--user-data-dir={profile}', 'about:blank']
        with (output/'browser.stderr.log').open('w', encoding='utf-8') as log:
            process = subprocess.Popen(args, stdout=log, stderr=log,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
                start_new_session=os.name != 'nt')
            tree.attach(process)
            port_file = profile/'DevToolsActivePort'
            while not port_file.exists():
                if process.poll() is not None:
                    raise RuntimeError('Headless browser exited before opening the isolated debug endpoint')
                if time.monotonic() >= deadline:
                    raise TimeoutError('Headless browser startup timed out')
                time.sleep(.05)
            endpoint = port_file.read_text().splitlines()
            if len(endpoint) < 2 or not endpoint[0].isdigit() or not endpoint[1].startswith('/devtools/browser/'):
                raise ValueError('Unexpected isolated browser endpoint')
            with connect(f'ws://127.0.0.1:{int(endpoint[0])}{endpoint[1]}', proxy=None,
                         open_timeout=max(1, deadline-time.monotonic()), max_size=32*1024*1024) as websocket:
                cdp = _CDP(websocket, deadline)
                target = cdp.call('Target.createTarget', {'url':'about:blank'}, session=False)['targetId']
                cdp.session = cdp.call('Target.attachToTarget', {'targetId':target, 'flatten':True}, session=False)['sessionId']
                cdp.call('Page.enable'); cdp.call('Network.enable')
                cdp.call('Browser.setDownloadBehavior', {'behavior':'deny'}, session=False)
                cdp.call('Emulation.setDeviceMetricsOverride', {'width':width, 'height':height, 'deviceScaleFactor':1, 'mobile':False})
                # Subresources can also target private networks. Intercept every
                # network request, including images/scripts/redirects, not only HTML.
                cdp.call('Fetch.enable', {'patterns':[{'urlPattern':'*','requestStage':'Request'}]})
                cdp.loaded = False
                navigated = cdp.call('Page.navigate', {'url':url})
                if navigated.get('errorText'):
                    raise ValueError('Navigation failed: '+navigated['errorText'])
                while not cdp.loaded:
                    cdp.receive()
                page = cdp.call('Runtime.evaluate', {'expression':
                    'JSON.stringify({url:location.href,title:document.title,text:document.body?document.body.innerText:"",ready:document.readyState})',
                    'returnByValue':True})
                content = json.loads(page['result']['value']); public_url(content['url'])
                observed = cdp.call('Runtime.evaluate', {'expression':DOM_LINKS_EXPRESSION, 'returnByValue':True})
                links = json.loads(observed['result']['value'])
                links.update(schema='public-dom-link-candidates/v1', status='candidate-not-verified',
                             requested_url=url, observed_page_url=content['url'], observed_at=a.now(),
                             downloaded=False, author_verified=False)
                documents = [row for row in cdp.documents if row['frame_id'] == navigated.get('frameId')]
                response = documents[-1] if documents else {}
                status = access_status(response.get('status'), content['title'], content['text'])
                links['source_access_status'] = status
                a.write(output/'page-links.json', links)
                image_data = cdp.call('Page.captureScreenshot', {'format':'png', 'captureBeyondViewport':False})['data']
                filename = 'page.png' if status == 'captured_pending_visual_review' else 'blocked-page.png'
                (output/filename).write_bytes(base64.b64decode(image_data, validate=True))
                (output/'page-text.txt').write_text(content['text'], encoding='utf-8')
                report.update(status=status, success=status == 'captured_pending_visual_review',
                    final_url=content['url'], title=content['title'], http_status=response.get('status'),
                    mime_type=response.get('mime_type'), screenshot=filename, screenshot_sha256=a.sha(output/filename),
                    text_file='page-text.txt', text_sha256=a.sha(output/'page-text.txt'),
                    links_file='page-links.json', links_sha256=a.sha(output/'page-links.json'),
                    blocked_document_requests=cdp.blocked, visual_review_required=True)
    except (OSError, ValueError, RuntimeError, TimeoutError, WebSocketException) as exc:
        report.update(status='capture_failed', error=f'{type(exc).__name__}: {str(exc)[:600]}')
    finally:
        tree.close()
        # Delete only this invocation's fresh anonymous profile, never user state.
        if profile.resolve().is_relative_to(output) and profile.name == 'browser-profile':
            try:
                shutil.rmtree(profile)
                report['anonymous_profile_removed'] = True
            except OSError:
                report['anonymous_profile_removed'] = False
        a.write(output/'capture.json', report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', required=True); parser.add_argument('--out', required=True)
    parser.add_argument('--browser'); parser.add_argument('--width', type=int, default=1280)
    parser.add_argument('--height', type=int, default=720); parser.add_argument('--timeout', type=float, default=45)
    args = parser.parse_args(argv)
    result = capture(args.url, args.out, executable=args.browser, width=args.width, height=args.height, timeout_seconds=args.timeout)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['success'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
