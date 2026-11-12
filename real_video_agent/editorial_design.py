"""Source-preserving evidence chrome, independent of capture and motion geometry.

This module never opens, resizes, crops or rewrites a source capture. Callers pass
the existing capture plane size/origin and composite that plane after the chrome.
Typography overflow is a repair request, never a reason to truncate attribution.
"""
from PIL import ImageDraw


PALETTE = dict(bg='#101113', white='#f1f2ed', muted='#b6bbb8', accent='#D1FE17')
SUBTITLE_SAFE_RECT = (60, 936, 1860, 1032)


def _width(value, font):
    return float(font.getlength(value))


def _wrap(value, width, font):
    lines = []
    for paragraph in value.split('\n'):
        current = ''
        for char in paragraph:
            if _width(char, font) > width:
                raise ValueError('Evidence text column is too narrow')
            if current and _width(current + char, font) > width:
                lines.append(current)
                current = ''
            current += char
        lines.append(current)
    return lines


def evidence_layout(shot, plane_size, origin, *, font_factory, palette=None,
                    source_note='作者报告 · 未独立复现'):
    """Return JSON-safe chrome geometry without changing ``shot`` or its plane.

    ``font_factory(size, bold=False)`` supplies the renderer's Chinese font.
    A critic's post may explicitly use ``社区个案 · 非统计结论`` as source_note;
    this function does not infer evidence strength from an account or platform.
    All rectangles use (left, top, right, bottom) in the fixed 1920x1080 canvas.
    """
    c = shot['community_capture']
    colors = {**PALETTE, **(palette or {})}
    x, y = map(int, origin)
    width, height = map(int, plane_size)
    if width <= 0 or height <= 0 or x < 0 or y < 180 or x + width > 1920:
        raise ValueError('Evidence plane must fit the editorial safe area')
    panel_width = width if shot['kind'] == 'document' else max(width, 1020)
    if x + panel_width > 1878:
        raise ValueError('Evidence chrome would leave the horizontal safe area')
    text_boxes = []

    def add(value, left, top, size, color, bold=False, role='text'):
        f = font_factory(size, bold)
        box = f.getbbox(value, anchor='lt')
        right = left + max(_width(value, f), box[2])
        bottom = top + box[3]
        text_boxes.append(dict(text=value, xy=[left, top], size=size, color=color,
                               bold=bold, role=role, rect=[left, top, right, bottom]))
        return right, bottom

    # One restrained source row: badge, account, then date. Source facts stay exact.
    header_y = y - 52
    add('原帖', x + 10, header_y + 4, 22, colors['bg'], True, 'original_label')
    identity = c['author'] + '  /  ' + c['date']
    available = panel_width - 94
    for size in (27, 26, 25, 24):
        if _width(identity, font_factory(size, True)) <= available:
            add(identity, x + 88, header_y + 2, size, colors['white'], True, 'identity')
            break
    else:
        # Two lines fit above the immutable evidence plane, without ellipses.
        author, date = c['author'], c['date']
        if max(_width(s, font_factory(24)) for s in (author, date)) > available:
            raise ValueError('Evidence author/date too long; use a wider reviewed layout')
        add(author, x + 88, y - 60, 24, colors['white'], False, 'author')
        add(date, x + 88, y - 31, 24, colors['muted'], False, 'date')

    # Explicitly distinguish the exact capture from the film's Chinese summary.
    summary_y = y + height + 18
    summary_x = x + 132
    summary_width = panel_width - 148
    summary_limit = 844
    chosen = None
    for size in (36, 35, 34, 33, 32):
        lines = _wrap(c['summary'], summary_width, font_factory(size, True))
        line_height = size + 9
        if summary_y + len(lines) * line_height - 9 <= summary_limit:
            chosen = size, lines, line_height
            break
    if chosen is None:
        raise ValueError('Evidence summary does not fit; shorten editorial summary without losing attribution')
    size, lines, line_height = chosen
    add('本片摘要', x + 15, summary_y + 8, 22, colors['accent'], True, 'summary_label')
    summary_bottom = summary_y
    for index, line in enumerate(lines):
        _, summary_bottom = add(line, summary_x, summary_y + index * line_height,
                                size, colors['white'], True, 'summary')

    # A single separated provenance row replaces two stacked footnotes.
    note_width = _width(source_note, font_factory(23))
    note_x = 1850 - note_width
    credit = shot['credit']
    for size in (24, 23, 22):
        if _width(credit, font_factory(size)) <= note_x - 72 - 56:
            add(credit, 72, 882, size, colors['muted'], False, 'credit')
            break
    else:
        raise ValueError('Evidence credit too long for footer; provide a concise accurate credit')
    add(source_note, note_x, 883, 23, colors['muted'], False, 'source_note')
    if note_x < 72 or any(b['rect'][3] >= SUBTITLE_SAFE_RECT[1] for b in text_boxes):
        raise ValueError('Evidence chrome would overlap subtitle area')

    return dict(version='evidence-v1', canvas_size=[1920, 1080], colors=colors,
                evidence_rect=[x, y, x + width, y + height],
                panel_rect=[x - 18, y - 68, x + panel_width + 18,
                            max(y + height + 14, summary_bottom + 13)],
                badge_rect=[x, header_y, x + 66, header_y + 34],
                summary_rule=[x, summary_y + 3, x + 3, summary_bottom],
                footer_rect=[70, 860, 1850, 918],
                subtitle_safe_rect=list(SUBTITLE_SAFE_RECT), text_boxes=text_boxes,
                source_note=source_note)


def draw_evidence_chrome(image, layout, *, font_factory):
    """Draw only evidence packaging; caller owns screenshot, headline and motion."""
    if image.size != tuple(layout['canvas_size']) or image.mode != 'RGBA':
        raise ValueError('Evidence chrome expects a 1920x1080 RGBA overlay')
    d = ImageDraw.Draw(image)
    d.rounded_rectangle(layout['panel_rect'], radius=18, fill=(8, 14, 18, 246))
    d.rounded_rectangle(layout['badge_rect'], radius=5, fill=layout['colors']['accent'])
    d.rectangle(layout['summary_rule'], fill=layout['colors']['accent'])
    d.line((70, 861, 1850, 861), fill=(115, 135, 125, 65), width=1)
    for item in layout['text_boxes']:
        d.text(item['xy'], item['text'], font=font_factory(item['size'], item['bold']),
               fill=item['color'], anchor='lt')
