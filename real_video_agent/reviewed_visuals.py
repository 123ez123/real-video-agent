"""Validation and frame preparation for deliberately reviewed source stills.

Still sequences are a separate evidence type from document-only reading shots:
each view is short, source-bound and tied to the narration review that selected it.
"""
from pathlib import Path
import hashlib
import math

from PIL import Image

from .download_support import digest


MAX_STILL_VIEW_SECONDS = 8


def reviewed_text_sha256(text):
    """SHA-256 of the exact UTF-8 beat text, with no normalization."""
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def reviewed_still_label(visual):
    """Return one concise Chinese source label for the rendered frame."""
    kind = {'browser_screenshot': '原帖截图', 'original_attached_image': '作者原图'}[visual['evidence_type']]
    context = visual.get('capture_context') or {}
    translation = context.get('translation') or visual.get('translation')
    suffix = ''
    if translation:
        value = str(translation).strip().lower()
        suffix = ' · 原文' if value in ('original', 'original_untranslated', 'untranslated', '原文') else ' · 浏览器译文'
    return f"{kind} · {visual['author']}{suffix}"


def actual_crop_bounds(path, crop=None):
    """Convert normalized x/y/width/height to deterministic source pixels."""
    with Image.open(path) as image:
        width, height = image.size
    if crop is None:
        return (0, 0, width, height)
    if (not isinstance(crop, (list, tuple)) or len(crop) != 4 or
            any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in crop)):
        raise ValueError('Reviewed still crop must use normalized x, y, width, height')
    x, y, w, h = crop
    if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > 1 or y + h > 1:
        raise ValueError('Reviewed still crop must stay within normalized image bounds')
    left, top = round(x * width), round(y * height)
    right, bottom = round((x + w) * width), round((y + h) * height)
    if right <= left or bottom <= top:
        raise ValueError('Reviewed still crop resolves to an empty pixel region')
    return (left, top, right, bottom)


def validate_reviewed_still(shot):
    """Verify a single still's provenance, crop, and human review binding."""
    visual = shot.get('reviewed_visual')
    if not isinstance(visual, dict):
        raise ValueError('Reviewed still needs reviewed_visual provenance')
    path = Path(visual.get('path', '')).resolve()
    if not path.is_file() or digest(path) != visual.get('sha256'):
        raise ValueError('Reviewed still source changed after host review')
    if not visual.get('page_url') or not visual.get('author'):
        raise ValueError('Reviewed still needs its source URL and author')
    if visual.get('evidence_type') not in ('browser_screenshot', 'original_attached_image'):
        raise ValueError('Reviewed still evidence type must be explicit')
    if visual.get('presentation', 'safe_area') not in ('safe_area', 'full_bleed'):
        raise ValueError('Reviewed still presentation must be safe_area or full_bleed')
    if visual.get('presentation') == 'full_bleed' and (
            visual['evidence_type'] != 'original_attached_image' or visual.get('crop') is None):
        raise ValueError('Full-bleed presentation requires an explicitly cropped original attached image')
    context = visual.get('capture_context')
    if visual['evidence_type'] == 'original_attached_image' and not context:
        raise ValueError('Original attached image needs capture context')
    if context:
        context_path = Path(context.get('path', '')).resolve()
        if not context_path.is_file() or digest(context_path) != context.get('sha256'):
            raise ValueError('Reviewed still capture context changed after review')
        if context.get('page_url') != visual.get('page_url') or context.get('method') != 'browser_screenshot':
            raise ValueError('Capture context must identify the same source page')
    if not visual.get('purpose'):
        raise ValueError('Reviewed still needs a distinct purpose')
    binding = visual.get('host_review_binding')
    required = ('review_id', 'reviewed_beat_id', 'reviewed_text_sha256', 'reviewed_at')
    if not isinstance(binding, dict) or any(not binding.get(key) for key in required):
        raise ValueError('Reviewed still needs an explicit host review binding')
    try:
        with Image.open(path) as image:
            image.verify()
    except (OSError, ValueError) as exc:
        raise ValueError('Reviewed still is not a valid image') from exc
    actual_crop_bounds(path, visual.get('crop'))
    visual['path'] = str(path)
    visual['sha256'] = digest(path)
    return visual


def validate_reviewed_sequence(shots):
    """Validate still durations and reject repeated evidence regions."""
    seen = set()
    for shot in shots:
        if shot.get('kind') != 'reviewed_still':
            continue
        if shot.get('duration', 0) > MAX_STILL_VIEW_SECONDS:
            raise ValueError('Reviewed still view exceeds 8 seconds')
        visual = validate_reviewed_still(shot)
        bounds = actual_crop_bounds(visual['path'], visual.get('crop'))
        key = (visual['sha256'], tuple(bounds))
        if key in seen:
            raise ValueError('Reviewed still region repeated; choose a distinct source view')
        seen.add(key)
    return shots
