"""Loopback-only, read-only production board. No credentials reach the browser."""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

from . import automation as a
from . import automation_usage

STATIC = Path(__file__).with_name('automation_ui')
PUBLIC = ('id', 'keywords', 'mode', 'status', 'stage', 'action', 'reason', 'error', 'created_at',
          'updated_at', 'calls', 'history', 'artifacts', 'decision')
ACTIVE_STAGES = {'research', 'select', 'promoted_select', 'acquire', 'draft',
                 'repair', 'compile', 'match', 'render'}


def display_job(root, row):
    public = {key: row.get(key) for key in PUBLIC}
    # The usage ledger contains only measured metadata, never prompts or private
    # owner logs. Older projects without a ledger are explicitly unrecorded.
    public['usage'] = {'recorded': False}
    if row.get('mode') == 'production':
        try:
            project = a.project_dir(root, row['id'])
            ledger = project/'flow/usage.jsonl'
            if ledger.is_file():
                totals = automation_usage.aggregate(ledger)
                events = automation_usage.read_events(ledger)
                stages = {name: dict(values, model_calls=sum(
                    ((event.get('count') if event.get('count') is not None else 1) or 0)
                    for event in events
                    if event.get('kind') == 'model_call'
                    if event.get('stage') == name))
                    for name, values in totals.items() if name != 'total'}
                totals['total']['model_calls'] = sum(
                    ((event.get('count') if event.get('count') is not None else 1) or 0)
                    for event in events if event.get('kind') == 'model_call')
                public['usage'] = {'recorded': True, 'by_stage': stages, 'total': totals['total'],
                                   'models': sorted({event['model'] for event in events
                                                     if event.get('kind') == 'model_call'
                                                     and isinstance(event.get('model'), str)})}
        except (OSError, ValueError, KeyError, TypeError):
            public['usage'] = {'recorded': False, 'unavailable': True}
    # advance() can run several synchronous stages before returning to the bridge.
    # Only overlay a currently running controller; approvals and error states stay
    # owned by the durable bridge row, never inferred from older flow files.
    if row.get('mode') != 'production' or row.get('status') != 'running':
        return public
    try:
        project = a.project_dir(root, row['id'])
        path = (project/'flow/state.json').resolve()
        if not path.is_relative_to(project) or not path.is_file():
            return public
        flow = a.read(path)
        if (isinstance(flow, dict) and flow.get('schema') == 'keyword-to-film/v1'
                and flow.get('keywords') == row.get('keywords')
                and flow.get('status') == 'running' and flow.get('pending') is None
                and isinstance(flow.get('stage'), str) and flow['stage'] in ACTIVE_STAGES):
            public['stage'] = flow['stage']
            public['stage_source'] = 'current_production_controller'
    except (OSError, ValueError, KeyError, TypeError):
        pass  # A concurrent partial write is not evidence of a new production stage.
    return public


def snapshot(root):
    cfg = a.config(root)
    rows = [display_job(root, row) for p in sorted((root/'jobs').glob('*.json'))
            for row in [a.read(p)]]
    try:
        state = a.hub(root, '/v1/state', owner=True)
        hub = {'connected': True, 'running': sum(r['state']=='claimed' for r in state.get('runs', [])),
               'queued': sum(r['state']=='queued' for r in state.get('runs', []))}
    except Exception:
        hub = {'connected': False, 'message': '中台未连接；下方是最近保存的项目状态'}
    acceptance = None
    if (root/'acceptance.json').exists():
        report = a.read(root/'acceptance.json')
        acceptance = {'passed': sum(t.get('passed') is True for t in report.get('tests', [])),
                      'total': len(report.get('tests', [])), 'at': report.get('finished_at')}
    return dict(jobs=rows, hub=hub, acceptance=acceptance, scheduled_production=False, read_only=True,
                worker_enabled=cfg['worker_enabled'], observed_at=a.now())


def handler(root):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def response_headers(self, code, size, mime):
            self.send_response(code)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(size))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; media-src 'self'; frame-ancestors 'none'; base-uri 'none'")

        def send(self, data, mime='application/json; charset=utf-8', status=200):
            self.response_headers(status, len(data), mime); self.end_headers(); self.wfile.write(data)

        def do_GET(self):
            port = self.server.server_port
            if self.headers.get('Host') not in (f'127.0.0.1:{port}', f'localhost:{port}'):
                return self.send(b'{"error":"invalid host"}', status=403)
            if self.headers.get('Sec-Fetch-Site') == 'cross-site':
                return self.send(b'{"error":"cross-site denied"}', status=403)
            url = urlsplit(self.path)
            try:
                if url.path == '/api/state':
                    return self.send(json.dumps(snapshot(root), ensure_ascii=False).encode())
                if url.path in ('/', '/app.js', '/style.css'):
                    name, mime = {'/': ('index.html', 'text/html; charset=utf-8'),
                                  '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
                                  '/style.css': ('style.css', 'text/css; charset=utf-8')}[url.path]
                    return self.send((STATIC/name).read_bytes(), mime)
                if url.path == '/artifact':
                    query = parse_qs(url.query)
                    episode_id = a.checked_id(query.get('id', [''])[0])
                    name = query.get('name', [''])[0]
                    row = a.read(root/'jobs'/f'{episode_id}.json')
                    if name not in row.get('artifacts', []):
                        raise ValueError('Artifact is not registered')
                    project = a.project_dir(root, episode_id)
                    path = (project/name).resolve()
                    if not path.is_relative_to(project) or not path.is_file():
                        raise ValueError('Artifact outside project or missing')
                    types = {'.mp4':'video/mp4', '.wav':'audio/wav', '.json':'application/json',
                             '.txt':'text/plain; charset=utf-8', '.md':'text/plain; charset=utf-8',
                             '.png':'image/png', '.jpg':'image/jpeg', '.jpeg':'image/jpeg'}
                    if path.suffix not in types:
                        raise ValueError('Unsupported artifact type')
                    size = path.stat().st_size; start, end = 0, size-1
                    requested = self.headers.get('Range')
                    if requested:
                        match = re.fullmatch(r'bytes=(\d+)-(\d*)', requested)
                        if not match: return self.send(b'', status=416)
                        start = int(match[1]); end = min(int(match[2]) if match[2] else end, end)
                        if start > end: return self.send(b'', status=416)
                    self.response_headers(206 if requested else 200, end-start+1, types[path.suffix])
                    self.send_header('Accept-Ranges', 'bytes')
                    if requested: self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
                    self.end_headers()
                    with path.open('rb') as stream:
                        stream.seek(start); remaining = end-start+1
                        while remaining:
                            chunk = stream.read(min(remaining, 65536))
                            if not chunk: break
                            self.wfile.write(chunk); remaining -= len(chunk)
                    return
                self.send(b'{"error":"not found"}', status=404)
            except (OSError, ValueError, KeyError):
                self.send(b'{"error":"unavailable"}', status=404)

    return Handler


def main(argv=None):
    parser = argparse.ArgumentParser(); parser.add_argument('--home'); parser.add_argument('--port', type=int)
    args = parser.parse_args(argv); root = a.home(args.home)
    port = args.port if args.port is not None else a.config(root)['dashboard_port']
    server = ThreadingHTTPServer(('127.0.0.1', port), handler(root))
    print(f'EZ dashboard http://127.0.0.1:{server.server_port}', flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
