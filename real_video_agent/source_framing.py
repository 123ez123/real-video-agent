"""Apply explicitly reviewed normalized source crops to render filter graphs."""
import math
from numbers import Real


def apply_reviewed_crop(graph, shot):
    """Crop the original source before existing filters, when review approved it.

    ``source_crop`` is normalized ``(x, y, width, height)``. A crop also needs
    a review flag and a visible footage label that tells viewers it is local.
    """
    if 'source_crop' not in shot or shot['source_crop'] is None:
        return graph

    crop = shot['source_crop']
    if not isinstance(crop, (list, tuple)) or len(crop) != 4:
        raise ValueError('source_crop must be normalized [x, y, width, height]')
    if any(isinstance(value, bool) or not isinstance(value, Real)
           or not math.isfinite(value) for value in crop):
        raise ValueError('source_crop coordinates must be finite numbers')
    x, y, width, height = (float(value) for value in crop)
    if (x < 0 or y < 0 or width <= 0 or height <= 0
            or x + width > 1 or y + height > 1):
        raise ValueError('source_crop must stay within normalized source bounds')
    if not (shot.get('source_crop_reviewed') is True or shot.get('crop_reviewed') is True):
        raise ValueError('source_crop requires explicit review')
    label = shot.get('footage_label')
    if not isinstance(label, str) or not any(word in label.lower() for word in ('局部', '裁切')):
        raise ValueError('Cropped source footage label must identify a local crop')
    if graph.count('[0:v]') != 1:
        raise ValueError('Filter graph must contain exactly one [0:v] source label')

    crop_filter = (f'[0:v]crop=trunc(iw*{width:.12g}/2)*2:'
                   f'trunc(ih*{height:.12g}/2)*2:'
                   f'trunc(iw*{x:.12g}/2)*2:'
                   f'trunc(ih*{y:.12g}/2)*2[sourcecrop];')
    return crop_filter + graph.replace('[0:v]', '[sourcecrop]', 1)
