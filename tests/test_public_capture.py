"""Public capture boundaries; real Chrome smoke evidence is separate from these tests."""
from pathlib import Path

import pytest

from real_video_agent import public_capture as capture


@pytest.mark.parametrize('url', ['http://example.com', 'file:///C:/private.txt', 'https://user:pass@example.com',
    'https://127.0.0.1', 'https://[::1]', 'https://10.0.0.1', 'https://192.168.1.1',
    'https://198.18.0.15', 'https://localhost', 'https://service.local', 'https://example.com:8443'])
def test_public_capture_refuses_private_or_credentialed_destinations(url):
    with pytest.raises(ValueError): capture.public_url(url, resolve=False)


def test_dns_private_network_is_blocked_but_existing_fake_ip_public_routing_is_preserved(monkeypatch):
    def address(value):
        monkeypatch.setattr(capture.socket, 'getaddrinfo', lambda *args, **kwargs: [(2,1,6,'',(value,443))])
    address('192.168.0.8')
    with pytest.raises(ValueError, match='private network'): capture.public_url('https://example.com')
    address('198.18.0.15')
    assert capture.public_url('https://example.com') == 'https://example.com'


@pytest.mark.parametrize('status,title,body,expected', [
    (403,'Forbidden','Access denied','access_restricted'),
    (429,'Slow down','Request limit','access_restricted'),
    (200,'Just a moment…','Verify you are human','access_challenge'),
    (200,'Sign in - Google Accounts','Account needed','access_challenge'),
    (200,'Example','Sign in to confirm you’re not a bot','access_challenge'),
    (None,'Unknown','No document response','http_error'),
    (200,'Blank','','empty_page'),
    (200,'Public post','Substantive public post content','captured_pending_visual_review'),
    (200, 'Reddit - Prove your humanity',
     'Prove your humanity\n\nWe’re committed to safety and security. But not for bots. '
     'Complete the challenge below and let us know you’re a real person.\n\nReddit, Inc. © "2026".',
     'access_challenge'),
    (200, '', 'Prove your humanity\nComplete the challenge below and let us know you’re a real person.', 'access_challenge'),
    (200, 'Public discussion of CAPTCHA', 'I saw “Prove your humanity” while visiting Reddit. Here are my observations.',
     'captured_pending_visual_review'),
])
def test_access_walls_are_not_successful_source_screenshots(status,title,body,expected):
    assert capture.access_status(status,title,body) == expected


def test_existing_capture_directory_is_never_overwritten(tmp_path, monkeypatch):
    browser = tmp_path/'browser'; browser.write_text('fixture executable never launched')
    destination = tmp_path/'evidence'; destination.mkdir(); (destination/'page.png').write_bytes(b'prior evidence')
    monkeypatch.setattr(capture, 'public_url', lambda url, **kw: url)
    with pytest.raises(FileExistsError): capture.capture('https://example.com', destination, executable=browser)
    assert (destination/'page.png').read_bytes() == b'prior evidence'


def test_document_redirect_to_private_url_is_rejected_before_navigation(monkeypatch):
    import json, time
    class Socket:
        def __init__(self): self.sent=[]
        def recv(self, **kwargs):
            return json.dumps({'method':'Fetch.requestPaused','params':{
                'requestId':'redirect','request':{'url':'https://127.0.0.1/private'}}})
        def send(self, value): self.sent.append(json.loads(value))
    websocket=Socket(); client=capture._CDP(websocket,time.monotonic()+5)
    client.receive()
    assert websocket.sent[0]['method'] == 'Fetch.failRequest'
    assert client.blocked == ['https://127.0.0.1/private']


def run_dom_links(elements):
    """Execute the exact static JS in Node against a tiny, non-network DOM fixture."""
    import json, shutil, subprocess
    node = shutil.which('node')
    if not node: pytest.skip('Node required for the fixed DOM expression regression')
    script = r"""
const vm = require('node:vm');
let raw = ''; process.stdin.setEncoding('utf8'); process.stdin.on('data', s => raw += s);
process.stdin.on('end', () => {
  const input = JSON.parse(raw);
  const root = items => ({querySelectorAll: selector => {
    if (selector !== '*') throw new Error('unexpected selector');
    return items.map(item => ({tagName:item.tag, baseURI:item.base || 'https://blog.example/posts/pi0',
      textContent:item.text || '', currentSrc:item.currentSrc || '',
      getAttribute: name => (item.attributes || {})[name] || null,
      shadowRoot:item.shadow ? root(item.shadow) : null}));
  }});
  const document = {...root(input.elements), baseURI:'https://blog.example/posts/pi0'};
  process.stdout.write(vm.runInNewContext(input.expression, {document, URL}, {timeout:2000}));
});
"""
    run = subprocess.run([node, '-e', script], input=json.dumps({'expression':capture.DOM_LINKS_EXPRESSION, 'elements':elements}),
                         text=True, capture_output=True, check=True, timeout=10)
    return json.loads(run.stdout)


def test_fixed_dom_media_collection_resolves_only_observed_http_links_and_open_shadow_roots():
    result = run_dom_links([
        {'tag':'A','attributes':{'href':'../case'},'text':' A   real case '},
        {'tag':'VIDEO','attributes':{'src':'/fallback.mp4'},'currentSrc':'https://cdn.example/actual.mp4'},
        {'tag':'SOURCE','attributes':{'src':'https://cdn.example/source.webm'}},
        {'tag':'IFRAME','attributes':{'src':'https://www.youtube.com/embed/observed-id'}},
        {'tag':'IFRAME','attributes':{'src':'javascript:alert(1)'}},
        {'tag':'VIDEO','currentSrc':'blob:https://blog.example/temporary'},
        {'tag':'A','attributes':{'href':'file:///private'}},
        {'tag':'A','attributes':{'href':'https://user:pass@example.com/secret'}},
        {'tag':'SCRIPT','text':'https://youtube.com/watch?v=not-observed-dom'},
        {'tag':'CUSTOM-PLAYER','shadow':[{'tag':'SOURCE','attributes':{'src':'/shadow.mp4'}},
                                      {'tag':'A','attributes':{'href':'http://example.com/public'}}]},
    ])
    assert [row['url'] for row in result['anchors']] == ['https://blog.example/case','http://example.com/public']
    assert result['anchors'][0]['text'] == 'A real case'
    assert {(row['attribute'],row['url']) for row in result['media']} == {
        ('currentSrc','https://cdn.example/actual.mp4'), ('src','https://blog.example/fallback.mp4'),
        ('src','https://cdn.example/source.webm'), ('src','https://www.youtube.com/embed/observed-id'),
        ('src','https://blog.example/shadow.mp4')}
    assert result['open_shadow_roots'] == 1


def test_fixed_dom_collection_caps_and_deduplicates_candidates():
    result = run_dom_links([{'tag':'A','attributes':{'href':f'/item/{n}'}} for n in range(410)] +
                          [{'tag':'SOURCE','attributes':{'src':f'/clip/{n}.mp4'}} for n in range(110)])
    assert len(result['anchors']) == 400 and len(result['media']) == 100
    assert result['truncated'] == {'nodes':False,'anchors':True,'media':True}
    duplicate = {'tag':'SOURCE','attributes':{'src':'/same.mp4'}}
    assert len(run_dom_links([duplicate,duplicate])['media']) == 1
    bounded = run_dom_links([{'tag':'DIV'} for _ in range(20001)] + [duplicate])
    assert bounded['media'] == [] and bounded['truncated']['nodes'] is True
