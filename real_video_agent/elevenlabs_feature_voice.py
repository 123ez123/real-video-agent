"""Prepare aligned cloned narration for a reviewed, private source-feature plan."""
import argparse
import base64
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.request import Request, build_opener

from .briefing_film import local
from .briefing_preview import read, sha, write
from .fish_voice import _NoRedirect
from .story_review import feature_inputs, validate


from .channel_voice import MODEL, TEMPO as CHANNEL_TEMPO, VOICE_ID


def boundaries(text, alignment, tempo=1.0):
    chars = alignment['characters']
    if ''.join(chars) != text:
        raise ValueError('ElevenLabs alignment differs from approved text')
    words = []
    previous = 0
    for char, start, end in zip(chars, alignment['character_start_times_seconds'],
                                alignment['character_end_times_seconds'], strict=True):
        if not all(math.isfinite(t) for t in (start, end)) or start < previous - .001 or end < start:
            raise ValueError('Invalid ElevenLabs character times')
        if char.strip():
            words.append(dict(text=char, offset=round(start * 1e7 / tempo), duration=round((end-start)*1e7 / tempo)))
        previous = end
    return words


def request_payload(text, model, voice=None):
    if model == 'eleven_v4':
        if not voice:
            raise ValueError('A voice ID is required for Eleven v4')
        return dict(inputs=[dict(text=text, voice_id=voice)], model_id=model, language_code='zh')
    if model == 'eleven_multilingual_v2':
        return dict(text=text, model_id=model, voice_settings=dict(
            speed=1.0, stability=.54, similarity_boost=.82, style=.12, use_speaker_boost=True))
    raise ValueError('Unsupported ElevenLabs narration model: ' + str(model))


def api_key():
    key = os.environ.get('ELEVENLABS_API_KEY', '').strip()
    if not key:
        raise ValueError('Configure ELEVENLABS_API_KEY in the production environment')
    return key


def download_aligned(text, model, voice, tempo, key, output):
    payload = json.dumps(request_payload(text, model, voice)).encode()
    route = 'text-to-dialogue' if model == 'eleven_v4' else f'text-to-speech/{voice}'
    req = Request(f'https://api.elevenlabs.io/v1/{route}/with-timestamps',
                  data=payload, headers={'Content-Type':'application/json', 'xi-api-key':key})
    with build_opener(_NoRedirect()).open(req, timeout=90) as result:
        data = json.load(result)
    words = boundaries(text, data['alignment'], tempo)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        target = Path(tmp)/'audio.wav'
        filters = ['-af', f'atempo={tempo}'] if tempo != 1.0 else []
        subprocess.run(['ffmpeg','-v','error','-i','pipe:0',*filters,'-ac','1','-ar','48000',str(target)],
                       input=base64.b64decode(data['audio_base64'], validate=True), check=True)
        target.replace(output)
    return words


def prepare(project):
    root = Path(project).resolve()
    plan = read(root/'feature.json')
    validate(plan, *feature_inputs(plan))
    model = plan.get('elevenlabs_model', 'eleven_multilingual_v2')
    voice = plan.get('elevenlabs_voice_id') or (
        VOICE_ID if model == MODEL else os.environ.get('ELEVENLABS_VOICE_ID', '').strip()
    )
    if not re.fullmatch(r'[A-Za-z0-9_-]+', voice):
        raise ValueError('Configure a valid ElevenLabs voice ID')
    key = api_key()
    for row in plan['shots']:
        if row['kind'] == 'native':
            continue
        text = row['text']
        wav = local(root, row['voice'])
        align = local(root, row['alignment'])
        payload = json.dumps(request_payload(text, model, voice)).encode()
        tempo = CHANNEL_TEMPO if model == 'eleven_v4' else 1.0
        cache_input = voice.encode() + payload
        if model == 'eleven_v4':
            cache_input += f'|atempo={tempo}'.encode()
        identity = hashlib.sha256(cache_input).hexdigest()
        if wav.is_file() and align.is_file():
            saved = read(align)
            if saved.get('request_hash') == identity and saved.get('wav_sha256') == sha(wav):
                continue
        wav.parent.mkdir(parents=True, exist_ok=True)
        align.parent.mkdir(parents=True, exist_ok=True)
        words = download_aligned(text, model, voice, tempo, key, wav)
        write(align, dict(text=text, words=words, provider='elevenlabs', model=model,
                          request_hash=identity, wav_sha256=sha(wav)))
        print(row['key'], flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    prepare(parser.parse_args().project)
