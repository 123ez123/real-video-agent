"""Render a private narrated source edit, retaining original sound and timed chart overlays."""
import argparse
import math
from pathlib import Path
import re
import subprocess
import tempfile
import unicodedata
import wave
from urllib.parse import urlsplit

import numpy as np

from .briefing_film import FPS, audit_streams, command, local, probe
from .packaging_plate import make_plate
from .source_callouts import events as callout_events
from .briefing_preview import ass_time, captions, escape, read, sha, write

RATE = 48000
SAMPLES_PER_FRAME = RATE // FPS
SHOT_FADE_SAMPLES = RATE // 100
NARRATION_LEAD_SAMPLES = 2 * SHOT_FADE_SAMPLES
NARRATION_PADDING_SECONDS = .08
HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Noto Sans CJK SC,30,&H00F1F4F1,&H00000000,&H00131615,&H00131615,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
WHITE, LIME, GREY, MUTED = "F1F4F1", "CFFE33", "AFBFB8", "334540"


def bgr(rgb):
    return rgb[4:6] + rgb[2:4] + rgb[:2]


class Graphics:
    def __init__(self, seconds):
        self.seconds = seconds
        self.events = []

    def event(self, tags, content, start=0, end=None, layer=1):
        finish = self.seconds if end is None else end
        self.events.append(f"Dialogue: {layer},{ass_time(start)},{ass_time(finish)},Default,,0,0,0,,"
                           + "{" + tags + "}" + content)

    def text(self, x, y, value, size, color=WHITE, *, bold=False, align=7, start=0, end=None, slide=False):
        position = rf"\move({x+18},{y},{x},{y},0,380)\fad(220,0)" if slide else rf"\pos({x},{y})"
        self.event(position + rf"\an{align}\fs{size}\b{int(bold)}\1c&H{bgr(color)}&",
                   escape(value), start, end)

    def rect(self, x, y, width, height, color, *, start=0, end=None, grow=0):
        width = round(width)
        if width < 1:
            return
        motion = rf"\fscx0\t(0,{grow},1,\fscx100)" if grow else ""
        self.event(rf"\pos({x},{y})\an7\p1\bord0\shad0\1c&H{bgr(color)}&" + motion,
                   f"m 0 0 l {width} 0 {width} {height} 0 {height}", start, end, layer=0)


def bound_captions(voice, text, seconds, *, start_offset=0):
    if voice["text"] != text:
        raise ValueError("Narration text differs from the aligned recording")
    pos, words = 0, []
    for word in voice["words"]:
        value = word["text"]
        a = text.index(value, pos)
        pos = a + len(value)
        start = start_offset + word["offset"] / 10_000_000
        words.append(dict(text=value, char_start=a, char_end=pos, raw_start=start,
                          raw_end=start + word["duration"] / 10_000_000))
    return captions({"clauses": [dict(text=text, words=words)]}, seconds)


def graphics(row, seconds, subs, brand):
    g = Graphics(seconds)
    g.rect(0, 0, 1280, 49, "131A19")
    g.rect(26, 13, 5, 25, LIME)
    g.text(44, 7, brand, 24, LIME, bold=True)
    g.text(1250, 10, row["credit"], 19, GREY, align=9)
    if row.get("kind") == "chart":
        card = row.get("packaging")
        if card:
            headline = card["headline"]
            ems = sum(1 if unicodedata.east_asian_width(c) in ("W", "F") else .6
                      for c in headline)
            size = min(148, int(1510 / max(ems, 1)))
            g.text(640, 313, headline, size, bold=True, align=5)
            if card.get("detail"):
                g.text(640, 426, card["detail"], 36, GREY, align=5)
        else:
            # Older plans keep their data and reveal one comparison at a time.
            items = row.get("items", [])
            g.text(68, 125, row["title"], 46, bold=True)
            for i, (value, label) in enumerate(items):
                start, end = seconds*i/len(items), seconds*(i+1)/len(items)
                g.text(68, 265, value, 72, LIME, bold=True, start=start, end=end)
                g.text(72, 382, label, 30, GREY, start=start, end=end)
    elif row.get("items"):
        g.text(65, 100, row["kicker"], 25, LIME)
        g.text(62, 145, row["title"], 50, bold=True)
        items = row["items"]
        if not 1 <= len(items) <= 3:
            raise ValueError("Use one to three comparison rows per shot")
        for i, (value, label) in enumerate(items):
            y = 263 + i * 111
            start = .35 + .48 * i
            window = row.get("highlights", {}).get(str(i))
            if window:
                g.rect(61, y-4, 5, 72, LIME, start=window[0], end=window[1])
            g.rect(65, y+76, 1142, 2, MUTED)
            g.text(78, y, label, 35, slide=True, start=start)
            g.text(1203, y-8, value, 48, LIME, align=9, bold=True, start=start, slide=True)
            if value.endswith("%"):
                percent = float(value[:-1])
                if not 0 <= percent <= 100:
                    raise ValueError("Percentage outside bar domain")
                g.rect(66, y+72, 1140*percent/100, 6, LIME, start=start, grow=750)
    else:
        g.text(258, 8, row["title"], 22, bold=True)
        if row.get("label"):
            until = row.get("comparison", {}).get("from")
            g.rect(0, 52, 238, 38, "26362F", end=until)
            g.text(14, 54, row["label"], 21, LIME, end=until)
        if row.get("comparison"):
            item = row["comparison"]
            for x, label in zip((0,640), item["labels"], strict=True):
                g.rect(x, 50, 640, 58, "26362F", start=item["from"])
                g.text(x+320, 59, label, 29, LIME, align=8, start=item["from"])
        g.events.extend(callout_events(row.get("callouts", []), seconds))
    g.rect(0, 654, 1280, 66, "101615")
    for cue in subs:
        g.text(640, 681, cue["text"], 34, align=5, bold=True, start=cue["start"], end=cue["end"])
    if row.get("kind") == "native":
        g.text(640, 681, row.get("sound_label", "原片同期声"), 24, GREY, align=5)
    return HEADER + "\n".join(g.events) + "\n"


def level(samples, target_db):
    rms = np.sqrt(np.mean(np.square(samples, dtype=np.float64)))
    return samples * (10 ** (target_db / 20) / max(rms, .0001))


def audit_levels(target):
    report = command(["ffmpeg","-hide_banner","-nostats","-i",target,"-vn",
                      "-af","ebur128=peak=true:framelog=verbose","-f","null","-"]).stderr.decode()
    loudness = re.findall(r"I:\s+(-?[\d.]+) LUFS", report)
    peaks = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", report)
    if not loudness or not peaks:
        raise ValueError("Unable to measure the encoded audio")
    if float(peaks[-1]) > -.5:
        raise ValueError("Encoded true peak exceeds delivery headroom")
    return {"loudness_lufs": float(loudness[-1]), "true_peak_dbtp": float(peaks[-1])}


def long_packaging_runs(shots):
    """Flag uninterrupted title-card time, including adjacent cards."""
    warnings = []
    keys = []
    frames = 0
    for shot in [*shots, {"kind": "end"}]:
        if shot["kind"] == "chart":
            keys.append(shot["key"])
            frames += shot["frames"]
        else:
            if frames > 5 * FPS:
                warnings.append({"shots": keys, "seconds": frames / FPS})
            keys = []
            frames = 0
    return warnings


def render(project):
    root = Path(project).resolve()
    plan_hash = sha(root / "feature.json")
    plan = read(root / "feature.json")
    if plan.get("scope") != "private-source-feature" or not plan.get("shots"):
        raise ValueError("Expected a populated private source feature")
    from .story_review import feature_inputs, validate
    validate(plan, *feature_inputs(plan))
    inputs = {}
    def bind(name):
        path = local(root, name)
        digest = sha(path)
        if inputs.setdefault(name, digest) != digest:
            raise ValueError("Input changed between shots")
        return path

    rows = plan["shots"]
    out = Path(tempfile.mkdtemp(prefix="source-feature-", dir=root))
    log, regions, parts = [], {}, []
    plate = out / "packaging.mp4"
    if any(row["kind"] == "chart" for row in rows):
        make_plate(plate, FPS)
    master = out / "audio.wav"
    with wave.open(str(master), "wb") as writer:
        writer.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        for i, row in enumerate(rows):
            if not row.get("evidence_url") or not row.get("credit"):
                raise ValueError("Missing source attribution")
            for url in [row["evidence_url"], *([row["url"]] if "media" in row and not row.get("local_demo") else [])]:
                if urlsplit(url).scheme != "https" or not urlsplit(url).hostname:
                    raise ValueError("Valid HTTPS evidence and media URLs are required")
            key = row["key"]
            if not re.fullmatch(r"[\w-]+", key) or key in [r["key"] for r in log]:
                raise ValueError("Invalid or duplicate shot key")
            kind = row["kind"]
            if kind not in {"still", "native", "footage", "chart"}:
                raise ValueError("Unknown shot kind")
            audio, subs = None, []
            if kind == "native":
                seconds = row["duration"]
            else:
                with wave.open(str(bind(row["voice"])), "rb") as reader:
                    if (reader.getframerate(), reader.getnchannels(), reader.getsampwidth()) != (RATE, 1, 2):
                        raise ValueError("Expected mono 48 kHz signed 16-bit voice")
                    audio = np.frombuffer(reader.readframes(reader.getnframes()), dtype="<i2") / 32768.
                if not len(audio) or np.max(np.abs(audio)) < .001:
                    raise ValueError("Missing narration signal")
                seconds = len(audio)/RATE + row.get("native_tail", 0) + NARRATION_PADDING_SECONDS
                subs = bound_captions(read(bind(row["alignment"])), row["text"], seconds,
                                      start_offset=NARRATION_LEAD_SAMPLES/RATE)
            if not math.isfinite(seconds) or seconds <= 0:
                raise ValueError("Invalid shot duration")
            frames = math.ceil(seconds * FPS - 1e-6)
            seconds = frames / FPS
            samples = frames * SAMPLES_PER_FRAME
            pcm = np.zeros((samples, 2))
            offset = row.get("at", 0)
            input_args = []
            graph = None
            if kind == "chart":
                input_args = ["-stream_loop","-1","-ss",str(i*1.37 % 12),"-i",plate]
            else:
                path = bind(row["media"])
                digest = sha(path)
                if row.get("local_demo"):
                    demo = row["local_demo"]
                    if sha(bind(demo["source"])) != demo["sha256"] or not demo.get("description"):
                        raise ValueError("Local demonstration source or attribution missing")
                if digest != row["sha256"] or not (row.get("url") or row.get("local_demo")):
                    raise ValueError("Original media identity or attribution missing")
                if kind == "still":
                    input_args = ["-loop","1","-framerate",FPS,"-i",path]
                else:
                    if offset < 0 or offset + seconds > probe(path) + .0001:
                        raise ValueError(f"{key}: source does not cover selected interval")
                    for a, z in regions.setdefault(digest, []):
                        if offset < z and a < offset + seconds:
                            raise ValueError("Repeated source interval: "+key)
                    regions[digest].append((offset, offset+seconds))
                    input_args = ["-ss",offset,"-i",path]
                    streams = command(["ffprobe","-v","error","-select_streams","a:0","-show_entries",
                                       "stream=index","-of","csv=p=0",path]).stdout.strip()
                    if streams:
                        raw = command(["ffmpeg","-v","error","-ss",offset,"-i",path,"-t",seconds,
                                       "-map","0:a:0","-ar",RATE,"-ac","2","-f","f32le","-"]).stdout
                        original = np.frombuffer(raw, dtype="<f4").reshape(-1, 2)[:samples]
                        if kind == "native" and (len(original) < samples-RATE*.04 or
                                                 not len(original) or np.max(np.abs(original)) < .001):
                            raise ValueError("Source sound window is empty or truncated")
                        if len(original):
                            position = np.arange(len(original))
                            fade = np.minimum(position, len(original)-1-position) / (RATE * .20)
                            gain = np.clip(fade, 0, 1)
                            if audio is not None:
                                # Keep ambience behind the bed. Lift only an explicit solo tail.
                                solo = np.clip((position-NARRATION_LEAD_SAMPLES-len(audio))/(RATE*.25), 0, 1) if row.get("native_tail") else 0
                                gain *= 10 ** ((-22 + 22*solo)/20)
                            pcm[:len(original)] += np.clip(level(original, -18)*gain[:, None], -.85, .85)
                    elif kind == "native" or row.get("native_tail"):
                        raise ValueError("Original-sound window has no audio stream")
                graph = (f"fps={FPS},scale=1280:604:force_original_aspect_ratio=decrease:"
                         "force_divisible_by=2,pad=1280:720:(ow-iw)/2:50+(604-ih)/2:color=0x101615,setsar=1")
            if audio is not None:
                # Use the existing padding to keep the shot fade off both
                # speech edges while preserving the approved shot duration.
                pcm[NARRATION_LEAD_SAMPLES:NARRATION_LEAD_SAMPLES+len(audio)] += level(audio, -18)[:,None]
            ramp = np.linspace(0, 1, min(len(pcm)//2, SHOT_FADE_SAMPLES))
            pcm[:len(ramp)] *= ramp[:,None]
            pcm[-len(ramp):] *= ramp[::-1,None]
            # Softly contain transient peaks without reducing the full shot to match one spike.
            pcm = np.sign(pcm) * np.where(np.abs(pcm) < .80, np.abs(pcm),
                                         .80 + .17 * np.tanh((np.abs(pcm)-.80)/.17))
            writer.writeframes((pcm*32767).astype("<i2").tobytes())
            ass = out / f"{i:03}.ass"
            ass.write_text(graphics(row, seconds, subs, plan["brand"]))
            part = out / f"{i:03}.mp4"
            vf = ",".join(filter(None, [graph, f"ass={ass.name}"]))
            vf_args = ["-vf", vf]
            if row.get("comparison"):
                item = row["comparison"]
                other = bind(item["media"])
                other_hash = sha(other)
                show = item["from"]
                if (kind != "footage" or other_hash != item["sha256"] or not item.get("url")
                        or not 0 < show < seconds or offset+seconds > probe(other)+.0001):
                    raise ValueError("Invalid synchronized comparison clip")
                intervals = regions.setdefault(other_hash, [])
                if any(offset+show < z and a < offset+seconds for a,z in intervals):
                    raise ValueError("Comparison would reuse footage")
                intervals.append((offset+show, offset+seconds))
                input_args += ["-ss", offset, "-i", other]
                tile = (f"fps={FPS},scale=628:470:force_original_aspect_ratio=decrease:"
                        "force_divisible_by=2,pad=640:552:(ow-iw)/2:(oh-ih)/2:color=0x101615,setsar=1")
                pair = (f"[0:v]split=2[a][b];[a]{graph}[stage];[b]{tile}[after];[1:v]{tile}[before];"
                        f"[before][after]hstack[pair];[stage][pair]overlay=0:102:"
                        f"enable='gte(t,{show})'[picture];[picture]ass={ass.name}[cut]")
                vf_args = ["-filter_complex_threads","2","-filter_complex",pair,"-map","[cut]"]
            args = ["ffmpeg","-nostdin","-v","error","-threads","2",*input_args,"-an","-filter_threads","2",
                    *vf_args,"-frames:v",frames,"-c:v","libx264","-threads","3","-preset","veryfast",
                    "-crf",("12" if kind == "chart" else "20"),"-pix_fmt","yuv420p",part]
            subprocess.run(list(map(str,args)),cwd=out,check=True)
            if abs(probe(part)-seconds) > .001:
                raise ValueError("Encoded shot length differs: "+key)
            parts.append(part)
            log.append({"key":key,"kind":kind,"start_frame":sum(x["frames"] for x in log),
                        "frames":frames,"captions":len(subs),"media_sha256":row.get("sha256")})
            print(key, frames, flush=True)
    concat = out / "parts.txt"
    concat.write_text("".join(f"file '{p.name}'\n" for p in parts))
    target = out / "feature.mp4"
    mix_args = ["-map","0:v","-map","1:a","-af","volume=-2.5dB"]
    if plan.get("music_bed"):
        bed = plan["music_bed"]
        track = bind(bed["media"])
        if sha(track) != bed["sha256"] or not bed.get("credit"):
            raise ValueError("Music file differs from credited bed")
        seconds = sum(s["frames"] for s in log) / FPS
        # Fixed music gain and a broad speech-frequency cut. Reserve source-sound windows.
        measured = subprocess.run(["ffmpeg", "-nostdin", "-i", str(track), "-af",
                                   "equalizer=f=2200:t=o:w=2:g=-5,volumedetect",
                                   "-f", "null", "-"], capture_output=True, check=True, text=True)
        rms = float(re.search(r"mean_volume: ([-.0-9]+) dB", measured.stderr).group(1))
        bed_gain = min(4., 10 ** ((-30-rms)/20))
        envelope = "1"
        for shot, item in zip(rows, log, strict=True):
            if shot["kind"] == "native" or shot.get("native_tail"):
                end = (item["start_frame"] + item["frames"]) / FPS
                start = item["start_frame"]/FPS if shot["kind"] == "native" else end-shot["native_tail"]-.08
                envelope += f"*min(1,max(0,max(({start}-t)/0.18,(t-{end})/0.18)))"
        mix = (f"[2:a]aresample=48000,equalizer=f=2200:t=o:w=2:g=-5,"
               f"volume='{bed_gain}*({envelope})':eval=frame,afade=t=out:st={max(0,seconds-.7)}:d=0.7[bed];"
               "[1:a][bed]amix=inputs=2:duration=first:normalize=0,volume=-2.5dB,alimiter=limit=0.88:level=0:latency=1[mix]")
        mix_args = ["-stream_loop","-1","-i",track,"-filter_complex",mix,"-map","0:v","-map","[mix]"]
    command(["ffmpeg","-v","error","-f","concat","-safe","1","-i",concat,"-i",master,*mix_args,"-c:v","copy","-c:a","aac","-b:a","160k",
             "-movflags","+faststart",target])
    seconds = sum(s["frames"] for s in log) / FPS
    holds = long_packaging_runs(log)
    if holds:
        print("Review prolonged packaging; cut to relevant action:", holds, flush=True)
    qa = audit_streams(target, seconds)
    command(["ffmpeg","-v","error","-xerror","-i",target,"-map","0:v","-map","0:a","-f","null","-"])
    if sha(root/"feature.json") != plan_hash or any(sha(local(root,n)) != h for n,h in inputs.items()):
        raise ValueError("Project inputs changed during render")
    write(out/"review.json",dict(shots=log, long_packaging_runs=holds, output_sha256=sha(target), plan_sha256=plan_hash, inputs=inputs,
                                 streams=qa, levels=audit_levels(target), full_decode=True, phone_listening_verified=False))
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    parser.add_argument("--elevenlabs", action="store_true",
                        help="Generate missing cloned-voice tracks from the signed plan before rendering")
    args = parser.parse_args()
    if args.elevenlabs:
        from .elevenlabs_feature_voice import prepare
        prepare(args.project)
    print(render(args.project))
