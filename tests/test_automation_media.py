"""Safe tests for the optional Feishu audio preview handoff.

All subprocess calls are faked; no Feishu message is sent.
"""
import json
import hashlib
from pathlib import Path
import subprocess

import pytest

from real_video_agent import automation as a
from real_video_agent import automation_media as media


def _runtime(tmp_path, *, enabled=True):
    root = tmp_path / "runtime"
    hub = tmp_path / "private-hub"
    project = tmp_path / "project"
    root.mkdir()
    project.mkdir()
    (project / "voice").mkdir()
    (project / "voice" / "narration.wav").write_bytes(b"fixture wav input")
    a.write(root / "config.json", {
        "scheduled_production": False,
        "feishu_media_enabled": enabled,
        "hub_home": str(hub),
    })
    a.write(hub / "config.json", {
        "channels": {"feishu": {"lark": "private-lark-cli", "user": "oc_private_owner"}}
    })
    return root, project


def _packet(binding="a" * 64, wav_sha=None):
    return {
        "sha256": binding,
        "inputs": {"voice/narration.wav": wav_sha or hashlib.sha256(b"fixture wav input").hexdigest()},
        "audio_seconds": 1.25,
    }


class FakeSubprocess:
    def __init__(self, *, send_code=0):
        self.calls = []
        self.send_code = send_code

    def run(self, args, **kwargs):
        args = [str(item) for item in args]
        self.calls.append((args, kwargs))
        if args[0] == "ffmpeg" and "-n" in args:
            Path(args[-1]).write_bytes(b"fake opus bytes")
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[0] == "ffprobe":
            return subprocess.CompletedProcess(args, 0, json.dumps({
                "format": {"duration": "1.25"}
            }), "")
        if args[0] == "private-lark-cli":
            return subprocess.CompletedProcess(args, 0, json.dumps({
                "code": self.send_code
            }), "")
        return subprocess.CompletedProcess(args, 0, "", "")

    @property
    def sends(self):
        return [args for args, _ in self.calls if args[0] == "private-lark-cli"]


def _patch_fakes(monkeypatch, packet, fake):
    monkeypatch.setattr(media.a, "config", lambda _root: {
        "scheduled_production": False,
        "feishu_media_enabled": True,
        "hub_home": str(fake.hub),
    })
    monkeypatch.setattr(media.a, "now", lambda: "2026-11-15T00:00:00+00:00")
    from real_video_agent import editorial_gates
    monkeypatch.setattr(editorial_gates, "audio_packet", lambda _project: packet)
    monkeypatch.setattr(media.subprocess, "run", fake.run)


def test_disabled_preview_returns_without_packet_or_subprocess(tmp_path, monkeypatch):
    root, project = _runtime(tmp_path, enabled=False)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("disabled preview must not inspect or send audio")

    from real_video_agent import editorial_gates
    monkeypatch.setattr(media.a, "config", lambda _root: {
        "scheduled_production": False, "feishu_media_enabled": False
    })
    monkeypatch.setattr(editorial_gates, "audio_packet", forbidden)
    monkeypatch.setattr(media.subprocess, "run", forbidden)

    assert media.send_audio(root, {}, project) == {"enabled": False}
    assert not (project / "voice" / "feishu").exists()


@pytest.fixture
def configured_sender(tmp_path, monkeypatch):
    root, project = _runtime(tmp_path)
    fake = FakeSubprocess()
    fake.hub = tmp_path / "private-hub"
    _patch_fakes(monkeypatch, _packet(), fake)
    return root, project, fake


def test_preview_is_version_bound_and_changed_record_hashes_are_rejected(configured_sender, monkeypatch):
    root, project, fake = configured_sender
    first = media.send_audio(root, {}, project)
    record = project / first["media"].replace(".opus", ".json")

    # A record that claims a different input binding must not be trusted.
    saved = a.read(record)
    saved["audio_binding"] = "b" * 64
    a.write(record, saved)
    send_count = len(fake.sends)
    with pytest.raises(ValueError, match="changed"):
        media.send_audio(root, {}, project)
    assert len(fake.sends) == send_count


def test_existing_preview_rejects_changed_opus_bytes(configured_sender):
    root, project, fake = configured_sender
    first = media.send_audio(root, {}, project)
    (project / first["media"]).write_bytes(b"changed opus bytes")

    send_count = len(fake.sends)
    with pytest.raises(ValueError, match="changed"):
        media.send_audio(root, {}, project)
    assert len(fake.sends) == send_count


def test_existing_preview_rejects_changed_narration_input_hash(configured_sender):
    root, project, fake = configured_sender
    first = media.send_audio(root, {}, project)
    record_path = project / first["media"].replace(".opus", ".json")
    saved = a.read(record_path)
    saved["wav_sha256"] = "different-input-hash"
    a.write(record_path, saved)

    send_count = len(fake.sends)
    with pytest.raises(ValueError, match="changed"):
        media.send_audio(root, {}, project)
    assert len(fake.sends) == send_count


def test_same_binding_is_idempotent_and_sends_only_once(configured_sender):
    root, project, fake = configured_sender
    first = media.send_audio(root, {}, project)
    call_count = len(fake.calls)

    second = media.send_audio(root, {}, project)

    assert second == first
    assert len(fake.sends) == 1
    assert len(fake.calls) == call_count


def test_transcode_is_normal_speed_and_targets_configured_bot_owner(configured_sender):
    root, project, fake = configured_sender
    result = media.send_audio(root, {}, project)

    transcode = next(args for args, _ in fake.calls if args[0] == "ffmpeg" and "-n" in args)
    assert "-c:a" in transcode and transcode[transcode.index("-c:a") + 1] == "libopus"
    assert "-b:a" in transcode and transcode[transcode.index("-b:a") + 1] == "96k"
    assert not any("atempo" in item or item in ("-af", "-filter:a", "-filter_complex")
                   for item in transcode)
    assert result["speed"] == 1.0

    send = fake.sends[0]
    assert send[send.index("--as") + 1] == "bot"
    assert send[send.index("--user-id") + 1] == "oc_private_owner"
    assert send[send.index("--audio") + 1] == "voice/feishu/" + result["audio_binding"] + ".opus"
    assert send[send.index("--idempotency-key") + 1] == "ez-audio-" + result["audio_binding"][:40]


def test_send_failure_does_not_write_success_record(tmp_path, monkeypatch):
    root, project = _runtime(tmp_path)
    fake = FakeSubprocess(send_code=1)
    fake.hub = tmp_path / "private-hub"
    _patch_fakes(monkeypatch, _packet(), fake)

    with pytest.raises(ValueError, match="not accepted"):
        media.send_audio(root, {}, project)

    feishu_dir = project / "voice" / "feishu"
    assert list(feishu_dir.glob("*.opus"))
    assert not list(feishu_dir.glob("*.json"))
    assert len(fake.sends) == 1


def test_unreceipted_same_duration_opus_is_regenerated_not_adopted(configured_sender):
    root, project, fake = configured_sender
    folder = project/'voice/feishu'; folder.mkdir()
    orphan = folder/('a'*64+'.opus')
    orphan.write_bytes(b'wrong but same-duration audio fixture')
    result = media.send_audio(root, {}, project)
    encodes = [args for args, _ in fake.calls if args[0] == 'ffmpeg' and '-n' in args]
    assert len(encodes) == 1 and '.working-' in encodes[0][-1]
    assert Path(encodes[0][-1]) != orphan
    assert orphan.read_bytes() == b'fake opus bytes'
    archived = list(folder.glob('*.orphan-*.opus'))
    assert len(archived) == 1 and archived[0].read_bytes() == b'wrong but same-duration audio fixture'
    assert result['opus_sha256'] == a.sha(orphan)
    assert len(fake.sends) == 1 and not list(folder.glob('*.working-*.opus'))


def test_failed_reencode_preserves_orphan_and_never_sends(configured_sender, monkeypatch):
    root, project, fake = configured_sender
    folder = project/'voice/feishu'; folder.mkdir()
    orphan = folder/('a'*64+'.opus'); orphan.write_bytes(b'old unbound evidence')
    original_run = fake.run
    def fail_encode(args, **kwargs):
        if str(args[0]) == 'ffmpeg' and '-n' in args:
            Path(args[-1]).write_bytes(b'partial failed encode')
            raise subprocess.CalledProcessError(1, args)
        return original_run(args, **kwargs)
    monkeypatch.setattr(media.subprocess, 'run', fail_encode)
    with pytest.raises(subprocess.CalledProcessError): media.send_audio(root, {}, project)
    assert orphan.read_bytes() == b'old unbound evidence'
    assert len(list(folder.glob('*.working-*.opus'))) == 1
    assert fake.sends == [] and not list(folder.glob('*.json'))


def test_input_change_during_encoding_stops_before_preview_replacement(configured_sender, monkeypatch):
    root, project, fake = configured_sender
    folder = project/'voice/feishu'; folder.mkdir()
    orphan = folder/('a'*64+'.opus'); orphan.write_bytes(b'old unbound evidence')
    original_run = fake.run
    def mutate_wav(args, **kwargs):
        response = original_run(args, **kwargs)
        if str(args[0]) == 'ffprobe':
            (project/'voice/narration.wav').write_bytes(b'new narration during conversion')
        return response
    monkeypatch.setattr(media.subprocess, 'run', mutate_wav)
    with pytest.raises(ValueError, match='changed during'): media.send_audio(root, {}, project)
    assert orphan.read_bytes() == b'old unbound evidence'
    assert fake.sends == [] and not list(folder.glob('*.json'))


def _delivery_fixture(tmp_path, *, enabled=True):
    root = tmp_path / 'runtime'; root.mkdir()
    hub = tmp_path / 'private-hub'; hub.mkdir()
    project = tmp_path / 'episode'; project.mkdir()
    (project / 'rendered').mkdir()
    (project / 'rendered/one-minute-final.mp4').write_bytes(b'fixture approved film')
    cover = project / 'post-delivery/film-hash/packaging/covers/shared.png'
    cover.parent.mkdir(parents=True)
    cover.write_bytes(b'fixture GPT cover')
    manifest_path = project / 'post-delivery/film-hash/packaging/final/manifest.json'
    manifest_path.parent.mkdir(parents=True)
    manifest = {'platforms': {
        'youtube': {'recommended_title': 'A grounded title', 'description': 'A concise description.',
                    'covers': [{'path': 'post-delivery/film-hash/packaging/covers/shared.png'}]},
        'bilibili': {'recommended_title': 'Another platform title', 'description': '平台简介。',
                     'covers': [{'path': 'post-delivery/film-hash/packaging/covers/shared.png'}]},
    }}
    a.write(manifest_path, manifest)
    extra = project / 'packaging/reviewed-extra.txt'; extra.parent.mkdir(); extra.write_bytes(b'bound too')
    a.write(root / 'config.json', {'scheduled_production': False, 'feishu_media_enabled': enabled,
                                   'hub_home': str(hub)})
    a.write(hub / 'config.json', {'channels': {'feishu': {
        'lark': 'private-lark-cli', 'user': 'oc_private_owner'
    }}})
    names = ['rendered/one-minute-final.mp4',
             'post-delivery/film-hash/packaging/covers/shared.png',
             'post-delivery/film-hash/packaging/final/manifest.json', 'packaging/reviewed-extra.txt']
    binding = {'schema': 'platform-delivery-binding/v1',
               'manifest': 'post-delivery/film-hash/packaging/final/manifest.json',
               'files': {name: a.sha(project / name) for name in names}}
    return root, hub, project, binding


class FakeDeliverySubprocess:
    def __init__(self, responses=None):
        self.calls = []
        self.responses = list(responses or [])

    def run(self, args, **kwargs):
        args = [str(x) for x in args]
        self.calls.append((args, kwargs))
        code = self.responses.pop(0) if self.responses else 0
        return subprocess.CompletedProcess(args, 0, json.dumps({'code': code}), '')

    @property
    def sends(self):
        return [args for args, _ in self.calls]


def test_delivery_disabled_returns_without_external_calls(tmp_path, monkeypatch):
    root, _, project, _ = _delivery_fixture(tmp_path, enabled=False)
    def forbidden(*_args, **_kwargs):
        raise AssertionError('disabled delivery must not invoke lark-cli')
    monkeypatch.setattr(media.subprocess, 'run', forbidden)
    assert media.send_delivery(root, {'id': 'scaniverse-short-01'}, project, {}) == {'enabled': False}


def test_delivery_verifies_every_bound_hash_before_first_send(tmp_path, monkeypatch):
    root, _, project, binding = _delivery_fixture(tmp_path)
    (project / 'packaging/reviewed-extra.txt').write_bytes(b'tampered unrelated bound asset')
    fake = FakeDeliverySubprocess(); monkeypatch.setattr(media.subprocess, 'run', fake.run)
    with pytest.raises(ValueError, match='asset changed'):
        media.send_delivery(root, {'id': 'scaniverse-short-01'}, project, binding)
    assert fake.sends == []
    assert not (project / 'packaging/feishu').exists()


def test_delivery_requires_manifest_itself_to_be_hash_bound(tmp_path, monkeypatch):
    root, _, project, binding = _delivery_fixture(tmp_path)
    binding['files'].pop(binding['manifest'])
    fake = FakeDeliverySubprocess(); monkeypatch.setattr(media.subprocess, 'run', fake.run)
    with pytest.raises(ValueError, match='manifest is not hash-bound'):
        media.send_delivery(root, {'id': 'scaniverse-short-01'}, project, binding)
    assert fake.sends == []


def test_delivery_payloads_are_bot_private_video_deduped_cover_and_copy(tmp_path, monkeypatch):
    root, _, project, binding = _delivery_fixture(tmp_path)
    fake = FakeDeliverySubprocess(); monkeypatch.setattr(media.subprocess, 'run', fake.run)
    result = media.send_delivery(root, {'id': 'scaniverse-short-01'}, project, binding)
    assert result == {'enabled': True, 'sent_count': 3}
    assert len(fake.sends) == 3
    assert fake.sends[0][fake.sends[0].index('--as') + 1] == 'bot'
    assert fake.sends[0][fake.sends[0].index('--user-id') + 1] == 'oc_private_owner'
    assert '--video' in fake.sends[0] and fake.sends[0][fake.sends[0].index('--video') + 1] == 'rendered/one-minute-final.mp4'
    assert fake.sends[0][fake.sends[0].index('--video-cover') + 1] == 'post-delivery/film-hash/packaging/covers/shared.png'
    image_sends = [args for args in fake.sends if '--image' in args]
    assert len(image_sends) == 1  # Same image referenced by two platform packages is sent once.
    assert image_sends[0][image_sends[0].index('--image') + 1] == 'post-delivery/film-hash/packaging/covers/shared.png'
    text_send = next(args for args in fake.sends if '--text' in args)
    body = text_send[text_send.index('--text') + 1]
    assert '尚未发布' in body and 'A grounded title' in body and 'Another platform title' in body
    assert all('--idempotency-key' in args and kwargs['check'] is True for args, kwargs in fake.calls)
    receipts = list((project / 'packaging/feishu').glob('*.json'))
    assert len(receipts) == 3 and all(a.read(p).get('receiver') == 'configured_authorized_owner' for p in receipts)


def test_delivery_same_binding_is_idempotent(tmp_path, monkeypatch):
    root, _, project, binding = _delivery_fixture(tmp_path)
    fake = FakeDeliverySubprocess(); monkeypatch.setattr(media.subprocess, 'run', fake.run)
    first = media.send_delivery(root, {'id': 'scaniverse-short-01'}, project, binding)
    count = len(fake.calls)
    second = media.send_delivery(root, {'id': 'scaniverse-short-01'}, project, binding)
    assert first == second == {'enabled': True, 'sent_count': 3}
    assert len(fake.calls) == count == 3


def test_video_only_delivery_uses_video_type_and_current_frame_without_manifest(tmp_path,monkeypatch):
    root,_,project,_=_delivery_fixture(tmp_path)
    name='rendered/one-minute-final.mp4';sha=a.sha(project/name)
    preview='rendered/preview.png'; (project/preview).write_bytes(b'current film frame')
    binding={'schema':'video-delivery-binding/v1','video_sha256':sha,'preview':preview,
             'files':{name:sha,preview:a.sha(project/preview)},'published':False}
    fake=FakeDeliverySubprocess();monkeypatch.setattr(media.subprocess,'run',fake.run)
    assert media.send_delivery(root,{'id':'fixture'},project,binding)=={'enabled':True,'sent_count':1}
    media.send_delivery(root,{'id':'fixture'},project,binding)
    assert len(fake.calls)==1 and '--video' in fake.sends[0] and '--file' not in fake.sends[0]
    assert fake.sends[0][fake.sends[0].index('--video-cover')+1]==preview
    assert '--image' not in fake.sends[0]
    (project/name).write_bytes(b'changed film')
    with pytest.raises(ValueError,match='asset changed'):
        media.send_delivery(root,{'id':'fixture'},project,binding)
    assert len(fake.calls)==1


def test_delivery_partial_failure_records_only_success_and_resume_skips_it(tmp_path, monkeypatch):
    root, _, project, binding = _delivery_fixture(tmp_path)
    first = FakeDeliverySubprocess([0, 1]); monkeypatch.setattr(media.subprocess, 'run', first.run)
    with pytest.raises(ValueError, match='not accepted'):
        media.send_delivery(root, {'id': 'scaniverse-short-01'}, project, binding)
    receipts = list((project / 'packaging/feishu').glob('*.json'))
    assert len(receipts) == 1 and len(first.sends) == 2

    retry = FakeDeliverySubprocess(); monkeypatch.setattr(media.subprocess, 'run', retry.run)
    result = media.send_delivery(root, {'id': 'scaniverse-short-01'}, project, binding)
    assert result == {'enabled': True, 'sent_count': 3}
    assert len(retry.sends) == 2  # Image retry then text; prior video receipt is reused.
    assert '--image' in retry.sends[0]
    assert '--text' in retry.sends[1]
    assert len(list((project / 'packaging/feishu').glob('*.json'))) == 3


def test_delivery_api_230055_preserves_sanitized_failure_and_no_success_receipt(tmp_path,monkeypatch):
    root,_,project,binding=_delivery_fixture(tmp_path)
    def rejected(args,**kwargs):
        raise subprocess.CalledProcessError(1,args,output='',stderr=
            'code=230055 The type of file upload does not match the type of message being sent. '
            'user=oc_private_owner Authorization: Bearer topsecret api_key=hiddenkey')
    monkeypatch.setattr(media.subprocess,'run',rejected)
    with pytest.raises(ValueError,match='sanitized diagnostics') as error:
        media.send_delivery(root,{'id':'fixture'},project,binding)
    folder=project/'packaging/feishu'
    assert not list(folder.glob('*.json'))
    records=list((folder/'failures').glob('*.json'));assert len(records)==1
    saved=a.read(records[0]); text=json.dumps(saved)
    assert saved['sent'] is False and saved['returncode']==1 and '230055' in text
    assert 'does not match' in text
    assert all(secret not in text+str(error.value) for secret in ['oc_private_owner','topsecret','hiddenkey'])


def test_video_preview_real_frame_is_hash_bound_and_idempotent(tmp_path):
    import shutil
    if not shutil.which('ffmpeg'): pytest.skip('ffmpeg required')
    project=tmp_path/'project';(project/'rendered').mkdir(parents=True)
    video=project/'rendered/one-minute-final.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=green:s=160x90:r=10',
                    '-t','0.2','-c:v','libx264','-pix_fmt','yuv420p',str(video)],check=True,capture_output=True)
    digest=a.sha(video)
    name,sha=media.video_preview(project,digest)
    from PIL import Image
    with Image.open(project/name) as image:
        assert image.width==1280 and image.height==720
        r,g,b=image.getpixel((640,360)); assert g>80 and g>r+50 and g>b+50
    before=(project/name).stat().st_mtime_ns
    assert media.video_preview(project,digest)==(name,sha)
    assert (project/name).stat().st_mtime_ns==before and a.sha(video)==digest
    (project/name).write_bytes(b'tampered preview')
    with pytest.raises(ValueError,match='preview changed'):
        media.video_preview(project,digest)
