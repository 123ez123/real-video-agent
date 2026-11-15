from pathlib import Path

import pytest

from real_video_agent import font_resolver


def test_mac_noto_fonts_are_selected(monkeypatch, tmp_path):
    fonts = tmp_path / "Library" / "Fonts"
    fonts.mkdir(parents=True)
    regular = fonts / "NotoSansCJKsc-Regular.otf"
    bold = fonts / "NotoSansCJKsc-Bold.otf"
    regular.touch()
    bold.touch()
    monkeypatch.delenv("REAL_VIDEO_FONT_REGULAR", raising=False)
    monkeypatch.delenv("REAL_VIDEO_FONT_BOLD", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(font_resolver, "_windows_candidates", lambda bold: [])
    monkeypatch.setattr(font_resolver, "_linux_candidates", lambda bold: [])
    assert font_resolver.resolve_font(False) == str(regular)
    assert font_resolver.resolve_font(True) == str(bold)


def test_invalid_explicit_font_override_fails_closed(monkeypatch, tmp_path):
    monkeypatch.setenv("REAL_VIDEO_FONT_REGULAR", str(tmp_path / "missing.otf"))
    with pytest.raises(RuntimeError, match="REAL_VIDEO_FONT_REGULAR"):
        font_resolver.resolve_font(False)


def test_existing_explicit_font_override_takes_precedence(monkeypatch, tmp_path):
    override = tmp_path / "user-font.otf"
    fallback = tmp_path / "Library" / "Fonts" / "NotoSansCJKsc-Regular.otf"
    override.touch()
    fallback.parent.mkdir(parents=True)
    fallback.touch()
    monkeypatch.setenv("REAL_VIDEO_FONT_REGULAR", str(override))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert font_resolver.resolve_font(False) == str(override)


def test_windows_font_priority_is_preserved(monkeypatch, tmp_path):
    windows = tmp_path / "msyh.ttc"
    linux = tmp_path / "NotoSansCJK-Regular.ttc"
    windows.touch()
    linux.touch()
    monkeypatch.delenv("REAL_VIDEO_FONT_REGULAR", raising=False)
    monkeypatch.setattr(font_resolver, "_windows_candidates", lambda bold: [str(windows)])
    monkeypatch.setattr(font_resolver, "_linux_candidates", lambda bold: [str(linux)])
    monkeypatch.setattr(font_resolver, "_mac_candidates", lambda bold: [])
    assert font_resolver.resolve_font(False) == str(windows)
