"""Free Fish Audio synthesis with alignment from the same audio stream."""

import base64
import hashlib
import http.client
import io
import json
import math
import os
import re
import ssl
import time
import unicodedata
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
import wave


FREE_MODEL = 's2.1-pro-free'
ENDPOINT = 'https://api.fish.audio/v1/tts/stream/with-timestamp'
STYLES = {'hook': 'excited', 'evidence': None, 'turn': 'curious', 'verdict': 'confident'}


class FishVoiceError(RuntimeError):
    def __init__(self, category, message, *, retryable=False, retry_after=None, diagnostic=None):
        super().__init__(f'Fish Audio [{category}]: {message}')
        self.category = category
        self.detail = message
        self.retryable = retryable
        self.retry_after = retry_after
        self._diagnostic_json = json.dumps(diagnostic,ensure_ascii=False,allow_nan=False) if diagnostic is not None else None

    @property
    def diagnostic(self):
        """An independent read-only snapshot; callers cannot mutate the error's evidence."""
        return json.loads(self._diagnostic_json) if self._diagnostic_json is not None else None


def voice_options(script):
    model = script.get('fish_model', FREE_MODEL)
    if model != FREE_MODEL:
        raise ValueError(f'Fish voice requires the free model {FREE_MODEL}')
    voice_id = script.get('fish_voice_id')
    if not isinstance(voice_id, str) or not re.fullmatch(r'[a-fA-F0-9]{32}', voice_id):
        raise ValueError('Fish voice requires a valid fish_voice_id for an existing Fish voice')
    return model, voice_id


def synthesis_config(script, text, delivery):
    model, voice_id = voice_options(script)
    if re.search(r'\[[^\[\]\r\n]+\]', text):
        raise ValueError('Use Fish delivery settings for bracketed voice cues')
    style = STYLES[delivery['intent']]
    emphasis = delivery.get('emphasis')
    spoken = text
    if emphasis is not None:
        if not isinstance(emphasis, str) or not emphasis.strip():
            raise ValueError('Fish emphasis needs a nonempty phrase from the narration')
        start = text.find(emphasis)
        if start < 0 or text.find(emphasis, start + 1) >= 0:
            raise ValueError('Fish emphasis must occur exactly once in the narration clause')
        spoken = text[:start] + '[emphasis]' + text[start:]
    if style:
        spoken = f'[{style}]' + spoken
    return dict(provider='fish', model=model, voice=voice_id, text=text, request_text=spoken,
                style=style, emphasis=emphasis, speed=1.0, format='wav', latency='balanced',
                timing='stream-with-timestamp')


def api_key():
    key = os.environ.get('FISH_API_KEY', '').strip()
    if not key and os.name == 'nt':
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as registry:
                value, _ = winreg.QueryValueEx(registry, 'FISH_API_KEY')
            if isinstance(value, str):
                key = value.strip()
        except OSError:
            pass
    if not key or not key.isascii() or any(char.isspace() for char in key):
        raise FishVoiceError('credentials', 'Set FISH_API_KEY to a valid API key')
    return key


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _http_failure(code, retry_after=None):
    if code == 401:
        return FishVoiceError('credentials', 'API key was rejected (HTTP 401)')
    if code == 402:
        return FishVoiceError('free_unavailable', 'Free synthesis is unavailable (HTTP 402)')
    if code == 403:
        return FishVoiceError('access', 'Free model or voice access was denied (HTTP 403)')
    if code == 404:
        return FishVoiceError('not_found', 'Timestamped endpoint or requested voice was unavailable (HTTP 404)')
    if code == 429:
        delay = int(retry_after) if retry_after and re.fullmatch(r'[0-9]{1,6}', retry_after) else None
        return FishVoiceError('rate_limit', 'Request was rate limited (HTTP 429)',
                              retryable=not retry_after or delay is not None, retry_after=delay)
    if code in (408, 425) or 500 <= code < 600:
        return FishVoiceError('service', f'Synthesis outcome uncertain (HTTP {code}); inspect before retry')
    return FishVoiceError('request', f'Timestamped synthesis request was rejected (HTTP {code})')


def _events(response):
    """Read SSE event blocks, including servers that omit the final blank line."""
    fields = []
    event_type = b'message'
    for line in response:
        field, _, value = line.rstrip(b'\r\n').partition(b':')
        if field == b'data':
            fields.append(value.removeprefix(b' '))
        elif field == b'event':
            event_type = value.strip()
        elif not field and not line.strip():
            if fields:
                yield event_type, b'\n'.join(fields)
            fields, event_type = [], b'message'
    if fields:
        yield event_type, b'\n'.join(fields)


def _seconds(value):
    return type(value) in (float, int) and 0 <= value < float('inf')


def _text_units(text):
    """Match spoken letters, marks and numbers to their original text offsets."""
    units = []
    offsets = []
    for index, char in enumerate(text):
        for unit in unicodedata.normalize('NFKC', char).casefold():
            if unicodedata.category(unit)[0] in 'LMN':
                units.append(unit)
                offsets.append(index)
    return ''.join(units), offsets


def _coalesce_boundaries(segments, text):
    """Group collapsed text at a shared measured boundary without assigning it a time interval."""
    words = []
    pending = []
    for segment in segments:
        if segment['duration'] == 0:
            previous = pending[-1] if pending else words[-1] if words else None
            if (previous is None or previous['char_end'] != segment['char_start']
                    or previous['offset'] + previous['duration'] != segment['offset']):
                raise FishVoiceError('alignment', 'Zero-duration timestamp is detached from its measured neighbor')
            pending.append(segment)
            continue
        if pending:
            previous = words[-1]
            if pending[-1]['char_end'] != segment['char_start'] or pending[-1]['offset'] != segment['offset']:
                _attach_erhua(previous, pending)
                words.append(segment)
            else:
                previous.setdefault('collapsed_segments', []).extend(pending)
                previous['text'] = text[previous['char_start']:segment['char_end']]
                previous['char_end'] = segment['char_end']
                previous['duration'] = segment['offset'] + segment['duration'] - previous['offset']
            pending.clear()
        else:
            words.append(segment)
    if pending:
        _attach_erhua(words[-1], pending)
    return words


def _attach_erhua(previous, pending):
    if len(pending) != 1 or pending[0]['text'] not in ('儿', '兒'):
        raise FishVoiceError('alignment', 'Zero-duration timestamp lacks a second adjacent measured neighbor')
    suffix = pending[0]
    previous['text'] += suffix['text']
    previous['char_end'] = suffix['char_end']
    previous['attached_suffix'] = dict(text=suffix['text'], offset=suffix['offset'],
                                       reason='zero-duration erhua suffix at preceding syllable end')


def _boundaries(text, snapshots, audio_seconds):
    expected, offsets = _text_units(text)
    cursor = 0
    previous_end = 0
    measured_segments = []
    for sequence in sorted(snapshots):
        chunk = snapshots[sequence]
        base = chunk.get('chunk_audio_offset_sec')
        alignment = chunk['alignment']
        duration = alignment.get('audio_duration')
        segments = alignment.get('segments')
        if (not _seconds(base) or not _seconds(duration) or not isinstance(segments, list)
                or not segments or base + duration > audio_seconds + .05):
            raise FishVoiceError('alignment', 'Timestamp chunk does not match the generated audio duration')
        for segment in segments:
            if not isinstance(segment, dict) or not isinstance(segment.get('text'), str):
                raise FishVoiceError('alignment', 'Timestamp segment lacks its text')
            units, _ = _text_units(segment['text'])
            if not units:
                continue
            start, end = segment.get('start'), segment.get('end')
            if (not _seconds(start) or not _seconds(end) or start > end or end > duration + .05
                    or base + start < previous_end - .000001 or base + end > audio_seconds + .05):
                raise FishVoiceError('alignment', 'Timestamp segment has invalid audio boundaries')
            if not expected.startswith(units, cursor):
                raise FishVoiceError('alignment', 'Timestamp segments do not match the narration text')
            end_cursor = cursor + len(units)
            char_start, char_end = offsets[cursor], offsets[end_cursor - 1] + 1
            if cursor and char_start <= offsets[cursor-1]:
                raise FishVoiceError('alignment', 'Timestamp segments split one written character')
            offset = round((base + start) * 1e7)
            end_tick = round((base + end) * 1e7)
            if start < end and end_tick <= offset:
                raise FishVoiceError('alignment', 'Timestamp segment has no measured duration')
            measured_segments.append(dict(type='WordBoundary', text=text[char_start:char_end],
                                          char_start=char_start, char_end=char_end,
                                          offset=offset, duration=end_tick - offset))
            cursor = end_cursor
            previous_end = base + end
    # Chunk boundaries are transport boundaries, not breaks in the measured
    # speech. Preserve strict absolute-tick/text adjacency across chunks before
    # grouping zero-duration characters with their real measured neighbors.
    boundaries = _coalesce_boundaries(measured_segments, text)
    if not boundaries or cursor != len(expected):
        raise FishVoiceError('alignment', 'Generated audio lacks complete word or character timestamps')
    return boundaries


def _read_stream(response, text):
    audio = bytearray()
    snapshots = {}
    sequences = set()
    try:
        for event_type, data in _events(response):
            if data == b'[DONE]':
                break
            event = json.loads(data)
            if not isinstance(event, dict):
                raise FishVoiceError('protocol', 'Expected a JSON object in the timestamp stream')
            if event_type == b'error' or 'error' in event:
                status = event.get('status_code')
                if type(status) is int and 400 <= status < 600:
                    failure = _http_failure(status)
                    # An error inside an accepted stream is not a pre-processing
                    # rejection: synthesis may already have consumed resources.
                    failure.retryable = False
                    raise failure
                raise FishVoiceError('service', 'Synthesis returned an error event')
            seq = event.get('chunk_seq')
            alignment = event.get('alignment')
            if type(seq) is not int or seq < 0 or alignment is not None and not isinstance(alignment, dict):
                raise FishVoiceError('protocol', 'Invalid timestamp stream chunk')
            sequences.add(seq)
            audio.extend(base64.b64decode(event['audio_base64'], validate=True))
            if alignment is not None:
                snapshots[seq] = event
    except (KeyError, TypeError, ValueError):
        raise FishVoiceError('protocol', 'Malformed timestamp stream payload') from None
    try:
        return _finish_stream(audio,snapshots,sequences,text)
    except FishVoiceError as exc:
        if exc.category != 'alignment':
            raise
        raise FishVoiceError(exc.category,exc.detail,retryable=exc.retryable,retry_after=exc.retry_after,
                             diagnostic=_alignment_diagnostic(text,audio,snapshots,sequences,exc)) from None


def _alignment_diagnostic(text,audio,snapshots,sequences,error):
    # Whitelist only the fields actually used by alignment validation. Never
    # retain an SSE event wholesale: it contains audio_base64 and may have extras.
    def scalar(value):
        if value is None or isinstance(value,(str,bool,int)):return value
        if isinstance(value,float):return value if math.isfinite(value) else str(value)
        return {'invalid_type':type(value).__name__}
    chunks=[]
    for seq,chunk in sorted(snapshots.items()):
        alignment=chunk['alignment'];segments=alignment.get('segments')
        chunks.append({'chunk_seq':seq,'chunk_audio_offset_sec':scalar(chunk.get('chunk_audio_offset_sec')),
            'audio_duration':scalar(alignment.get('audio_duration')),
            'segments':[{key:scalar(segment.get(key)) for key in ('text','start','end')}
                        if isinstance(segment,dict) else {'invalid_type':type(segment).__name__}
                        for segment in segments] if isinstance(segments,list) else {'invalid_type':type(segments).__name__}})
    seconds=None
    try:
        with wave.open(io.BytesIO(audio),'rb') as wav:
            seconds=len(wav.readframes(len(audio)))/(wav.getsampwidth()*wav.getnchannels()*wav.getframerate())
    except (wave.Error,EOFError,ZeroDivisionError):
        pass
    return {'schema':'fish-alignment-failure/v1','captured_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
            'category':error.category,'error':error.detail,
            'narration_text':text,'audio_duration_seconds':seconds,'audio_bytes':len(audio),
            'audio_sha256':hashlib.sha256(audio).hexdigest(),'received_chunk_sequences':sorted(sequences),
            'latest_snapshot_per_chunk':True,'chunks':chunks,'listening_reviewed':False}


def _finish_stream(audio,snapshots,sequences,text):
    if not snapshots or set(snapshots) != sequences:
        raise FishVoiceError('alignment', 'Generated audio is missing one or more timestamp snapshots')
    try:
        with wave.open(io.BytesIO(audio), 'rb') as wav:
            samples = wav.readframes(len(audio))
            frame_size = wav.getsampwidth() * wav.getnchannels()
            audio_seconds = len(samples) / frame_size / wav.getframerate()
    except (wave.Error, EOFError, ZeroDivisionError):
        raise FishVoiceError('audio', 'Timestamp stream did not contain a valid WAV') from None
    if not audio_seconds:
        raise FishVoiceError('audio', 'Timestamp stream returned an empty WAV')
    last_chunk = snapshots[max(snapshots)]
    boundaries = _boundaries(text, snapshots, audio_seconds)
    last_audio_end = last_chunk['chunk_audio_offset_sec'] + last_chunk['alignment']['audio_duration']
    if abs(last_audio_end - audio_seconds) > .05:
        raise FishVoiceError('alignment', 'Timestamp stream duration does not match the generated WAV')
    return bytes(audio), boundaries


def _request(config, key):
    body = dict(text=config['request_text'], reference_id=config['voice'], format=config['format'],
                latency=config['latency'], prosody={'speed': config['speed']})
    request = Request(ENDPOINT, data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
                      headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json',
                               'model': FREE_MODEL, 'Accept': 'text/event-stream'})
    try:
        with build_opener(_NoRedirect()).open(request, timeout=45) as response:
            if response.headers.get_content_type() != 'text/event-stream':
                raise FishVoiceError('protocol', 'Expected an audio and timestamp event stream')
            return _read_stream(response, config['text'])
    except HTTPError as exc:
        with exc:
            raise _http_failure(exc.code, exc.headers.get('Retry-After')) from None
    except (URLError, OSError, http.client.HTTPException) as exc:
        reason = exc.reason if isinstance(exc, URLError) else exc
        if isinstance(reason, ssl.SSLError):
            raise FishVoiceError('tls', 'TLS verification or negotiation failed') from None
        category = 'timeout' if isinstance(reason, TimeoutError) else 'network'
        raise FishVoiceError(category, 'Timestamp stream outcome uncertain; inspect before retry') from None


def synthesize(config):
    if config.get('provider') != 'fish' or config.get('model') != FREE_MODEL:
        raise ValueError(f'Fish synthesis requires the explicit free model {FREE_MODEL}')
    key = api_key()
    for attempt in range(1, 4):
        try:
            return _request(config, key)
        except FishVoiceError as exc:
            if exc.category != 'rate_limit' or not exc.retryable or attempt == 3 or (exc.retry_after is not None and exc.retry_after > 15):
                raise
            time.sleep(exc.retry_after if exc.retry_after is not None else 2 ** (attempt - 1))
