from copy import deepcopy

from PIL import Image
import pytest

from real_video_agent.editorial_design import evidence_layout, draw_evidence_chrome
from real_video_agent.minute_pipeline import font


def evidence(kind='video', **capture):
    return dict(kind=kind, credit='来源：maggie / Blender 室内短片',
                community_capture=dict(path='must-not-be-opened.png', author='maggie',
                                       date='2026-11-11',
                                       summary='作者自评：光影成形，细节仍需改进', **capture))


def overlaps(a, b):
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


@pytest.mark.parametrize('kind,size,origin', [
    ('video', (804, 444), (60, 330)),
    ('video', (1020, 98), (60, 330)),
    ('document', (996, 514), (462, 260)),
])
def test_real_capture_geometries_keep_evidence_and_subtitle_space(kind, size, origin):
    shot = evidence(kind)
    shot.update(motion_group_frames=173, motion_offset_frames=87, motion_panel_height=445)
    before = deepcopy(shot)
    layout = evidence_layout(shot, size, origin, font_factory=font)
    assert shot == before
    assert layout['evidence_rect'] == [*origin, origin[0] + size[0], origin[1] + size[1]]
    assert all(not overlaps(box['rect'], layout['evidence_rect']) for box in layout['text_boxes'])
    assert all(not overlaps(box['rect'], layout['subtitle_safe_rect']) for box in layout['text_boxes'])
    assert all(0 <= box['rect'][0] < box['rect'][2] <= 1920 for box in layout['text_boxes'])
    summary = ''.join(box['text'] for box in layout['text_boxes'] if box['role'] == 'summary')
    assert summary == shot['community_capture']['summary']


def test_chrome_composition_preserves_every_evidence_pixel():
    shot = evidence()
    plane = Image.new('RGBA', (804, 444), (101, 51, 201, 255))
    layout = evidence_layout(shot, plane.size, (60, 330), font_factory=font)
    overlay = Image.new('RGBA', (1920, 1080))
    draw_evidence_chrome(overlay, layout, font_factory=font)
    overlay.alpha_composite(plane, (60, 330))
    assert overlay.crop(layout['evidence_rect']).tobytes() == plane.tobytes()
    assert overlay.crop(layout['subtitle_safe_rect']).getbbox() is None


def test_evidence_strength_is_explicit_not_inferred_from_document_type():
    shot = evidence('document')
    kwargs = dict(plane_size=(996, 514), origin=(462, 260), font_factory=font)
    assert evidence_layout(shot, **kwargs)['source_note'] == '作者报告 · 未独立复现'
    assert evidence_layout(shot, **kwargs, source_note='社区个案 · 非统计结论')['source_note'] == '社区个案 · 非统计结论'


def test_long_date_uses_two_lines_without_losing_original_text():
    shot = evidence('document')
    shot['community_capture'].update(author='真实作者名', date='9小时前（抓取于2026-11-13）')
    layout = evidence_layout(shot, (500, 270), (710, 260), font_factory=font)
    rows = {b['role']: b for b in layout['text_boxes']}
    assert rows['author']['text'] == '真实作者名'
    assert rows['date']['text'] == '9小时前（抓取于2026-11-13）'
    assert not overlaps(rows['date']['rect'], layout['evidence_rect'])


@pytest.mark.parametrize('field,value,match', [
    ('summary', '这个结论需要完整保留。' * 50, 'summary does not fit'),
    ('author', '很长的真实作者名称' * 30, 'author/date too long'),
])
def test_overflow_requests_repair_instead_of_truncating_evidence(field, value, match):
    shot = evidence()
    shot['community_capture'][field] = value
    with pytest.raises(ValueError, match=match):
        evidence_layout(shot, (804, 444), (60, 330), font_factory=font)


def test_extremely_narrow_document_requests_a_wider_reviewed_layout():
    with pytest.raises(ValueError, match='author/date too long'):
        evidence_layout(evidence('document'), (80, 514), (920, 260), font_factory=font)


def test_credit_overflow_is_not_silently_hidden():
    shot = evidence()
    shot['credit'] = '来源必须准确保留' * 100
    with pytest.raises(ValueError, match='credit too long'):
        evidence_layout(shot, (804, 444), (60, 330), font_factory=font)
