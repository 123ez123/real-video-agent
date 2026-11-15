"""Cross-platform resolution for the Chinese fonts used by raster renderers."""
import os
from pathlib import Path


def _windows_candidates(bold):
    return ['C:/Windows/Fonts/msyhbd.ttc' if bold else 'C:/Windows/Fonts/msyh.ttc']


def _linux_candidates(bold):
    return ['/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc' if bold
            else '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc']


def _mac_candidates(bold):
    filename = 'NotoSansCJKsc-Bold.otf' if bold else 'NotoSansCJKsc-Regular.otf'
    candidates = [Path.home() / 'Library/Fonts' / filename, Path('/Library/Fonts') / filename]
    # PingFang is a built-in macOS fallback when the optional Noto font is absent.
    candidates.append('/System/Library/Fonts/PingFang.ttc')
    return [str(path) for path in candidates]


def resolve_font(bold=False):
    variable = 'REAL_VIDEO_FONT_BOLD' if bold else 'REAL_VIDEO_FONT_REGULAR'
    explicit = os.environ.get(variable)
    if explicit is not None:
        path = Path(explicit).expanduser()
        if not path.is_absolute() or not path.is_file():
            raise RuntimeError(f'{variable} must name an existing absolute font file')
        return str(path)

    candidates = _windows_candidates(bold) + _linux_candidates(bold) + _mac_candidates(bold)
    for candidate in candidates:
        if Path(candidate).is_file():
            return str(candidate)
    raise RuntimeError(f'Chinese font not available; set {variable} to an absolute font path')
