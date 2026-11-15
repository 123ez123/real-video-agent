"""Local, opt-in machine transcription for already downloaded source media.

This creates a timestamped research aid only. It neither fetches source media
nor represents listening review, verified quotations, or source approval.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path
import re
import uuid


DEFAULT_MODEL = 'tiny.en'
MODEL_REPOSITORIES = {
    'tiny.en': 'Systran/faster-whisper-tiny.en',
    'tiny': 'Systran/faster-whisper-tiny',
    'base.en': 'Systran/faster-whisper-base.en',
    'base': 'Systran/faster-whisper-base',
    'small.en': 'Systran/faster-whisper-small.en',
    'small': 'Systran/faster-whisper-small',
    'medium.en': 'Systran/faster-whisper-medium.en',
    'medium': 'Systran/faster-whisper-medium',
    'large-v1': 'Systran/faster-whisper-large-v1',
    'large-v2': 'Systran/faster-whisper-large-v2',
    'large-v3': 'Systran/faster-whisper-large-v3',
    'large': 'Systran/faster-whisper-large-v3',
    'distil-large-v2': 'Systran/faster-distil-whisper-large-v2',
    'distil-medium.en': 'Systran/faster-distil-whisper-medium.en',
    'distil-small.en': 'Systran/faster-distil-whisper-small.en',
    'distil-large-v3': 'Systran/faster-distil-whisper-large-v3',
}
SHA256_RE = re.compile(r'^[0-9a-f]{64}$')


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _load_model(model_name: str, model_cache: Path | None, *, allow_model_download: bool = False):
    """Load only a known Systran CTranslate2 repository on the local CPU."""
    repository = MODEL_REPOSITORIES.get(model_name)
    if repository is None:
        raise ValueError(f'Unsupported model {model_name!r}; choose a listed Systran model name')
    try:
        from faster_whisper import WhisperModel
        from faster_whisper.utils import download_model
    except ImportError as exc:
        raise RuntimeError('Install the optional dependency with pip install -e ".[transcription]"') from exc

    cache_args = {'cache_dir': str(model_cache)} if model_cache else {}
    try:
        snapshot = Path(download_model(model_name, local_files_only=True, **cache_args)).resolve()
        downloaded = False
    except Exception as exc:
        # The only permitted network access is the fixed public model repository
        # selected above. Source-media URLs and custom model repository IDs are
        # never passed to Hugging Face.
        if not allow_model_download:
            raise FileNotFoundError(
                f'Model {model_name!r} is not available in the local Hugging Face cache; '
                'use --allow-model-download explicitly to fetch only its approved model files'
            ) from exc
        snapshot = Path(download_model(model_name, local_files_only=False, **cache_args)).resolve()
        downloaded = True
    if not snapshot.is_dir():
        raise ValueError('Model cache did not resolve to a local snapshot directory')
    model = WhisperModel(str(snapshot), device='cpu', compute_type='int8')
    try:
        package_version = importlib.metadata.version('faster-whisper')
    except importlib.metadata.PackageNotFoundError:
        package_version = 'unknown'
    try:
        ctranslate_version = importlib.metadata.version('ctranslate2')
    except importlib.metadata.PackageNotFoundError:
        ctranslate_version = 'unknown'
    checksums = {file.relative_to(snapshot).as_posix(): sha256_file(file)
                 for file in sorted(snapshot.rglob('*')) if file.is_file()}
    return model, {
        'name': model_name, 'repository': repository, 'repository_url': f'https://huggingface.co/{repository}',
        'revision': snapshot.name, 'snapshot_sha256': checksums,
        'downloaded_this_run': downloaded, 'download_source': 'Hugging Face model repository' if downloaded else 'local cache',
        'package': 'faster-whisper', 'package_version': package_version,
        'inference_engine': 'CTranslate2', 'inference_engine_version': ctranslate_version,
        'device': 'cpu', 'compute_type': 'int8',
    }


def _seconds(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError(f'Invalid {label} timestamp')
    return round(float(value), 3)


def _format_time(value):
    milliseconds = round(value * 1000)
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    seconds, milliseconds = divmod(milliseconds, 1000)
    return f'{hours:02d}:{minutes:02d}:{seconds:02d}.{milliseconds:03d}'


def _collect(segments, info):
    collected = []
    greatest_end = 0.0
    for segment in segments:
        start = _seconds(segment.start, 'segment start')
        end = _seconds(segment.end, 'segment end')
        if end < start:
            raise ValueError('Segment end precedes start')
        words = []
        for word in getattr(segment, 'words', None) or []:
            word_start = _seconds(word.start, 'word start')
            word_end = _seconds(word.end, 'word end')
            if word_end < word_start:
                raise ValueError('Word end precedes start')
            words.append({'start': word_start, 'end': word_end,
                          'text': str(word.word),
                          'probability': getattr(word, 'probability', None)})
            greatest_end = max(greatest_end, word_end)
        collected.append({'start': start, 'end': end, 'text': str(segment.text), 'words': words})
        greatest_end = max(greatest_end, end)
    duration = getattr(info, 'duration', None)
    if duration is not None:
        duration = _seconds(duration, 'source duration')
        if greatest_end > duration + 1.0:
            raise ValueError('Transcript timestamps extend beyond decoded media duration')
    return collected, duration, greatest_end


def transcribe_media(source, *, expected_sha256: str, output_dir, model_cache=None,
                     model: str = DEFAULT_MODEL, language: str | None = None,
                     allow_model_download: bool = False):
    """Transcribe one local file into a new directory and bind it to its SHA-256.

    The only remote fetch this API can perform is a missing, allow-listed
    Systran model snapshot. The input media must already exist locally.
    """
    source_text = str(source)
    if re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*://', source_text):
        raise ValueError('Source must be an already downloaded local file, not a URL')
    input_path = Path(source).expanduser().resolve()
    if not input_path.is_file():
        raise FileNotFoundError(input_path)
    if not isinstance(expected_sha256, str) or not SHA256_RE.fullmatch(expected_sha256):
        raise ValueError('A lowercase SHA-256 for the input file is required')
    before_hash = sha256_file(input_path)
    if before_hash != expected_sha256:
        raise ValueError('Input media SHA-256 does not match the supplied binding')
    target = Path(output_dir).expanduser().resolve()
    if target.exists():
        raise FileExistsError(f'Refusing to overwrite an existing transcript output: {target}')
    if model not in MODEL_REPOSITORIES:
        raise ValueError(f'Unsupported model {model!r}; arbitrary model repositories are not allowed')
    cache_path = Path(model_cache).expanduser().resolve() if model_cache else None
    if not isinstance(allow_model_download, bool):
        raise ValueError('allow_model_download must be a boolean')
    engine, model_info = _load_model(model, cache_path, allow_model_download=allow_model_download)
    generated_at = datetime.now(timezone.utc).isoformat()
    segments_iter, info = engine.transcribe(str(input_path), word_timestamps=True,
                                            vad_filter=False, language=language)
    segments, duration, greatest_end = _collect(list(segments_iter), info)
    after_hash = sha256_file(input_path)
    if after_hash != before_hash:
        raise ValueError('Input media changed while transcription was running')
    detected_language = getattr(info, 'language', None)
    probability = getattr(info, 'language_probability', None)
    text_lines = [f'# Machine transcript · {input_path.name}',
                  f'# Source SHA-256: {before_hash}',
                  f'# Model: {model_info["name"]} ({model_info["repository"]} @ {model_info["revision"]})',
                  f'# Language: {detected_language or "unknown"}',
                  '# Automated transcript only; listening_reviewed=false; verify against original audio.', '']
    for segment in segments:
        text_lines.append(f'[{_format_time(segment["start"])} --> {_format_time(segment["end"])}] {segment["text"].strip()}')
        for word in segment['words']:
            text_lines.append(f'  [{_format_time(word["start"])} --> {_format_time(word["end"])}] {word["text"]}')
    text_bytes = ('\n'.join(text_lines).rstrip() + '\n').encode('utf-8')
    output = {
        'schema': 'local-source-transcript/v1', 'generated_at': generated_at,
        'source': {'path': str(input_path), 'filename': input_path.name,
                   'sha256': before_hash, 'size_bytes': input_path.stat().st_size},
        'model': model_info,
        'language': {'detected': detected_language, 'probability': probability,
                     'requested': language},
        'transcription': {'segments': segments, 'segment_count': len(segments),
                          'word_count': sum(len(segment['words']) for segment in segments),
                          'decoded_duration_seconds': duration,
                          'last_timestamp_seconds': greatest_end,
                          'word_timestamps_requested': True, 'vad_filter': False},
        'integrity': {'source_sha256_before': before_hash, 'source_sha256_after': after_hash,
                      'source_unchanged': True, 'text_sha256': hashlib.sha256(text_bytes).hexdigest(),
                      'coverage_statement': 'Model output only; no claim that all audible speech was captured.'},
        'review': {'listening_reviewed': False, 'quotes_verified': False,
                   'source_claims_approved': False},
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    work_dir = target.parent / f'.{target.name}.tmp-{uuid.uuid4().hex}'
    work_dir.mkdir()
    (work_dir/'transcript.txt').write_bytes(text_bytes)
    (work_dir/'transcript.json').write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    work_dir.rename(target)
    return {'output_dir': str(target), 'transcript_json': str(target/'transcript.json'),
            'transcript_text': str(target/'transcript.txt'), 'source_sha256': before_hash,
            'segments': len(segments), 'words': output['transcription']['word_count'],
            'listening_reviewed': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', help='Already downloaded local audio/video file')
    parser.add_argument('--sha256', required=True, help='Expected SHA-256 of the source file')
    parser.add_argument('--output', required=True, help='New output directory; existing directories are refused')
    parser.add_argument('--model-cache', help='Optional Hugging Face cache directory, e.g. on D:')
    parser.add_argument('--model', default=DEFAULT_MODEL, choices=sorted(MODEL_REPOSITORIES))
    parser.add_argument('--language', help='Optional language code; defaults to model language detection')
    parser.add_argument('--allow-model-download', action='store_true',
                        help='Allow fetching missing files for the selected allow-listed model from Hugging Face')
    args = parser.parse_args(argv)
    result = transcribe_media(args.source, expected_sha256=args.sha256, output_dir=args.output,
                              model_cache=args.model_cache, model=args.model, language=args.language,
                              allow_model_download=args.allow_model_download)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
