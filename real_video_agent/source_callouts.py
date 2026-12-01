"""Short, attributed editorial overlays on moving source footage, shared by both edit paths."""
import math

from .briefing_preview import ass_time, escape


def events(callouts, seconds, offset=0):
    """Return ASS events for the existing 1280×720 board without changing source coverage."""
    result, previous = [], 0
    for item in callouts:
        a, z = item["start"], item["end"]
        title, detail = item["title"], item["detail"]
        if not all(isinstance(v, (int,float)) and math.isfinite(v) for v in (a,z)):
            raise ValueError("Invalid overlay timestamps")
        if not previous <= a < z <= seconds or z-a < .6:
            raise ValueError("Source overlays must fit disjoint readable intervals")
        if not all(isinstance(t,str) and t.strip() and "\n" not in t for t in (title, detail)):
            raise ValueError("Invalid callout text")
        if len(title)>14 or len(detail)>20:
            raise ValueError("Source overlay text is too long")
        previous = z
        prefix = f"Dialogue: 2,{ass_time(offset+a)},{ass_time(offset+z)},"
        # Explicit tags let the same layout work with either film's base style.
        base = r"\an7\bord0\shad0\fad(160,180)"
        def add(tags, content):
            result.append(prefix+"Default,,0,0,0,,{"+base+tags+"}"+content)
        add(r"\pos(61,464)\p1\1c&H1C241F&\1a&H10&", "m 0 0 l 464 0 464 110 0 110")
        add(r"\pos(61,464)\p1\1c&H33FECF&","m 0 0 l 6 0 6 110 0 110")
        add(r"\move(99,474,83,474,0,260)\fnNoto Sans CJK SC\fs30\b1\1c&H33FECF&",escape(title))
        add(r"\pos(83,528)\fnNoto Sans CJK SC\fs22\b0\1c&HF1F4F1&",escape(detail))
    return result
