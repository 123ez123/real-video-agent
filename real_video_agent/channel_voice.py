"""Default narration for new EZ channel videos."""

from urllib.error import HTTPError, URLError
import re
import math

VOICE_ID = '13SIKAkwMEHYXyDYdGRl'
MODEL = 'eleven_v4'
TEMPO = 1.2


def video_voice_config():
    return dict(voice_provider='elevenlabs', elevenlabs_voice_id=VOICE_ID,
                elevenlabs_model=MODEL, elevenlabs_tempo=TEMPO,
                voice_profile='expressive_natural')


def synthesis_config(script, text):
    voice=script['elevenlabs_voice_id']
    model=script['elevenlabs_model']
    tempo=script['elevenlabs_tempo']
    if not isinstance(voice,str) or not re.fullmatch(r'[A-Za-z0-9_-]+',voice):
        raise ValueError('Configure a valid ElevenLabs voice ID')
    if model!=MODEL or isinstance(tempo,bool) or not isinstance(tempo,(int,float)) or not math.isfinite(tempo) or not .5<=tempo<=2:
        raise ValueError('Invalid ElevenLabs channel model or tempo')
    return dict(provider='elevenlabs',text=text,voice=voice,model=model,tempo=tempo)


def synthesize(config, output):
    from .elevenlabs_feature_voice import api_key, download_aligned
    try:
        return download_aligned(config['text'], config['model'], config['voice'],
                                config['tempo'], api_key(), output)
    except HTTPError as exc:
        raise ValueError(f'ElevenLabs narration request failed (HTTP {exc.code})') from None
    except URLError:
        raise ValueError('ElevenLabs narration service is unreachable') from None
