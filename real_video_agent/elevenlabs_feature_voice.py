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


def boundaries(text, alignment):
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
            words.append(dict(text=char, offset=round(start * 1e7), duration=round((end-start)*1e7)))
        previous = end
    return words


def request_payload(text, model):
    if model == 'eleven_v4':
        return dict(text=text, model_id=model, language_code='zh',
                    voice_settings=dict(speed=1.08, stability=0.5))
    if model == 'eleven_multilingual_v2':
        return dict(text=text, model_id=model, voice_settings=dict(
            speed=1.0, stability=.54, similarity_boost=.82, style=.12, use_speaker_boost=True))
    raise ValueError('Unsupported ElevenLabs narration model: ' + str(model))


def prepare(project):
    root = Path(project).resolve()
    plan = read(root/'feature.json')
    validate(plan, *feature_inputs(plan))
    voice = os.environ['ELEVENLABS_VOICE_ID'].strip()
    key = os.environ['ELEVENLABS_API_KEY'].strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]+', voice) or not key:
        raise ValueError('Configure an ElevenLabs voice ID and API key')
    model = plan.get('elevenlabs_model', 'eleven_multilingual_v2')
    for row in plan['shots']:
        if row['kind'] == 'native':
            continue
        text = row['text']
        wav = local(root, row['voice'])
        align = local(root, row['alignment'])
        payload = json.dumps(request_payload(text, model)).encode()
        identity = hashlib.sha256(voice.encode()+payload).hexdigest()
        if wav.is_file() and align.is_file():
            saved = read(align)
            if saved.get('request_hash') == identity and saved.get('wav_sha256') == sha(wav):
                continue
        wav.parent.mkdir(parents=True, exist_ok=True)
        align.parent.mkdir(parents=True, exist_ok=True)
        req = Request(f'https://api.elevenlabs.io/v1/text-to-speech/{voice}/with-timestamps',
                      data=payload, headers={'Content-Type':'application/json', 'xi-api-key':key})
        with build_opener(_NoRedirect()).open(req, timeout=90) as result:
            data = json.load(result)
        words = boundaries(text, data['alignment'])
        with tempfile.TemporaryDirectory(dir=wav.parent) as tmp:
            target = Path(tmp)/'audio.wav'
            subprocess.run(['ffmpeg','-v','error','-i','pipe:0','-ac','1','-ar','48000',str(target)],
                           input=base64.b64decode(data['audio_base64'], validate=True), check=True)
            target.replace(wav)
        write(align, dict(text=text, words=words, provider='elevenlabs', model=model,
                          request_hash=identity, wav_sha256=sha(wav)))
        print(row['key'], flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    prepare(parser.parse_args().project)
