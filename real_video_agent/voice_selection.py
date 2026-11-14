"""Load and validate the host's selected default narrator for new projects."""

import json
import math
from pathlib import Path

from .fish_voice import voice_options


SELECTION_PATH = Path(__file__).resolve().parents[1] / 'examples' / 'voices' / 'selected-narrator.json'


def selected_voice_config(path=None):
    """Return the validated Fish config for new narration, failing closed."""
    selection_path = Path(path) if path is not None else SELECTION_PATH
    try:
        selection = json.loads(selection_path.read_text(encoding='utf-8-sig'))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f'Current selected narrator configuration is unavailable or invalid: {selection_path}') from exc
    if not isinstance(selection, dict):
        raise ValueError('Current selected narrator configuration must be an object')
    if selection.get('voice_provider') != 'fish':
        raise ValueError('Current selected narrator must use the Fish provider')
    if 'fish_model' not in selection or 'fish_voice_id' not in selection or 'speed' not in selection:
        raise ValueError('Current selected narrator must specify Fish model, voice ID and speed')
    speed = selection.get('speed')
    if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not math.isfinite(speed) or speed != 1.0:
        raise ValueError('Current selected narrator must use Fish at original speed 1.0')
    try:
        model, voice_id = voice_options(selection)
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError(f'Current selected narrator configuration is invalid: {exc}') from exc
    return dict(voice_provider='fish', fish_model=model, fish_voice_id=voice_id,
                voice_profile='expressive_natural')
