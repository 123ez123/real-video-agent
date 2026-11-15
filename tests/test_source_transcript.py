import hashlib
import json
from pathlib import Path
import sys
from types import ModuleType
from types import SimpleNamespace

import pytest

from real_video_agent import source_transcript as transcript


class FakeModel:
    def __init__(self):
        self.options = None

    def transcribe(self, source, **options):
        self.options = options
        words = [SimpleNamespace(start=.2, end=.6, word=' Hello', probability=.98),
                 SimpleNamespace(start=.7, end=1.1, word=' world.', probability=.97)]
        segments = [SimpleNamespace(start=.2, end=1.2, text=' Hello world.', words=words)]
        return iter(segments), SimpleNamespace(language='en', language_probability=.99, duration=2.0)


@pytest.fixture
def bound_source(tmp_path, monkeypatch):
    source = tmp_path/'source.mp4'
    source.write_bytes(b'local fixture audio/video')
    engine = FakeModel()
    monkeypatch.setattr(transcript, '_load_model', lambda model, cache, *, allow_model_download=False: (engine, {
        'name': model, 'repository': 'Systran/faster-whisper-tiny.en', 'repository_url':
        'https://huggingface.co/Systran/faster-whisper-tiny.en', 'revision': 'fixture-revision',
        'snapshot_sha256': {'model.bin': 'a'*64}, 'downloaded_this_run': False,
        'download_source': 'local cache', 'package': 'faster-whisper', 'package_version': 'fixture',
        'inference_engine': 'CTranslate2', 'inference_engine_version': 'fixture',
        'device': 'cpu', 'compute_type': 'int8'}))
    return source, engine


def test_transcribes_only_sha_bound_local_file_and_writes_auditable_word_times(tmp_path, bound_source):
    source, engine = bound_source
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    output = tmp_path/'transcript-001'
    result = transcript.transcribe_media(source, expected_sha256=digest, output_dir=output,
                                         model_cache=tmp_path/'cache')
    doc = json.loads((output/'transcript.json').read_text(encoding='utf-8'))
    text = (output/'transcript.txt').read_text(encoding='utf-8')
    assert result['listening_reviewed'] is False
    assert doc['source']['sha256'] == digest
    assert doc['review'] == {'listening_reviewed': False, 'quotes_verified': False,
                             'source_claims_approved': False}
    assert doc['transcription']['word_count'] == 2
    assert doc['transcription']['segments'][0]['words'][0]['start'] == .2
    assert doc['integrity']['text_sha256'] == hashlib.sha256((output/'transcript.txt').read_bytes()).hexdigest()
    assert '00:00:00.200 --> 00:00:00.600' in text
    assert engine.options == {'word_timestamps': True, 'vad_filter': False, 'language': None}


def test_rejects_remote_media_and_wrong_source_hash(tmp_path, bound_source):
    source, _ = bound_source
    with pytest.raises(ValueError, match='local file'):
        transcript.transcribe_media('https://example.test/source.mp4', expected_sha256='a'*64,
                                    output_dir=tmp_path/'out')
    with pytest.raises(ValueError, match='does not match'):
        transcript.transcribe_media(source, expected_sha256='a'*64, output_dir=tmp_path/'out')
    assert not (tmp_path/'out').exists()


def test_refuses_existing_output_and_unknown_model(tmp_path, bound_source):
    source, _ = bound_source
    output = tmp_path/'existing'; output.mkdir(); (output/'keep.txt').write_text('preserve')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    with pytest.raises(FileExistsError):
        transcript.transcribe_media(source, expected_sha256=digest, output_dir=output)
    with pytest.raises(ValueError, match='arbitrary model repositories'):
        transcript.transcribe_media(source, expected_sha256=digest, output_dir=tmp_path/'out', model='owner/custom')
    assert (output/'keep.txt').read_text() == 'preserve'


def _fake_faster_whisper(monkeypatch, downloader, snapshot):
    package = ModuleType('faster_whisper')
    package.__path__ = []
    package.WhisperModel = lambda path, **kwargs: SimpleNamespace(path=path, options=kwargs)
    utils = ModuleType('faster_whisper.utils')
    utils.download_model = downloader
    monkeypatch.setitem(sys.modules, 'faster_whisper', package)
    monkeypatch.setitem(sys.modules, 'faster_whisper.utils', utils)
    return snapshot


def test_model_cache_miss_does_not_download_by_default(tmp_path, monkeypatch):
    calls = []
    snapshot = tmp_path/'snapshot'; snapshot.mkdir(); (snapshot/'model.bin').write_bytes(b'fixture')
    def download(name, *, local_files_only, **kwargs):
        calls.append((name, local_files_only, kwargs))
        raise OSError('local cache miss')
    _fake_faster_whisper(monkeypatch, download, snapshot)
    with pytest.raises(FileNotFoundError, match='local Hugging Face cache'):
        transcript._load_model('tiny.en', tmp_path/'cache')
    assert len(calls) == 1 and calls[0][1] is True


def test_model_download_requires_explicit_opt_in_and_stays_on_allowlisted_repo(tmp_path, monkeypatch):
    calls = []
    snapshot = tmp_path/'snapshot'; snapshot.mkdir(); (snapshot/'model.bin').write_bytes(b'fixture')
    def download(name, *, local_files_only, **kwargs):
        calls.append((name, local_files_only))
        if local_files_only:
            raise OSError('local cache miss')
        return str(snapshot)
    _fake_faster_whisper(monkeypatch, download, snapshot)
    model, info = transcript._load_model('tiny.en', tmp_path/'cache', allow_model_download=True)
    assert calls == [('tiny.en', True), ('tiny.en', False)]
    assert info['downloaded_this_run'] is True
    assert info['repository'] == 'Systran/faster-whisper-tiny.en'
    assert model.options == {'device': 'cpu', 'compute_type': 'int8'}
