"""Content-addressed local video ingestion and auditable visual-cut indexing.

This module does not identify objects, infer model provenance, read captions, or
grant reuse rights. FFmpeg's scene score is a pixel-change heuristic, not a
semantic model. See docs/scene-index.md for its limits and the JSON contract.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import time
from typing import Any, Iterable

SCHEMA = "real-video-agent.scene-index/v1"
ALGORITHM = "ffmpeg-scene-score-nms-v1"
# Refuse network/playlist demuxers even when a user names a playlist .mp4.
# This utility ingests self-contained media, not URLs or file-reference lists.
MEDIA_FORMATS = "mov,matroska,webm,avi,mpegts,mpeg,ogg,flv,asf,nut"


class SceneIndexError(RuntimeError):
    """An input, integrity check, dependency, or FFmpeg operation failed."""


@dataclass(frozen=True)
class SceneConfig:
    threshold: float = 0.20
    min_seconds: float = 1.0
    max_seconds: float = 15.0
    detection_width: int = 320
    keyframe_width: int = 640
    keyframes_per_scene: int = 3
    sheet_columns: int = 4
    sheet_rows: int = 5
    threads: int = 2
    timeout_seconds: int = 1800
    max_source_bytes: int = 4 * 1024 ** 3

    def validate(self) -> None:
        for name in ("threshold", "min_seconds", "max_seconds"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise SceneIndexError(f"{name} must be finite")
        if not 0 < self.threshold <= 1:
            raise SceneIndexError("threshold must be in (0, 1]")
        if self.min_seconds < 0.01 or self.max_seconds < 2 * self.min_seconds:
            raise SceneIndexError("min_seconds must be at least 0.01; max_seconds must be at least 2 * min_seconds")
        for name in ("detection_width", "keyframe_width", "keyframes_per_scene", "sheet_columns", "sheet_rows", "threads", "timeout_seconds", "max_source_bytes"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise SceneIndexError(f"{name} must be a positive integer")
        if not 32 <= self.detection_width <= 1920 or not 32 <= self.keyframe_width <= 1920:
            raise SceneIndexError("image widths must be between 32 and 1920")
        if self.keyframes_per_scene > 5 or self.sheet_columns * self.sheet_rows > 100:
            raise SceneIndexError("at most 5 keyframes/scene and 100 thumbnails/sheet")


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_path(root: Path, relative: str | Path) -> Path:
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts:
        raise SceneIndexError(f"Unsafe artifact path: {relative}")
    target = root / rel
    for part in [target, *target.parents]:
        if part == root.parent:
            break
        if part.is_symlink():
            raise SceneIndexError(f"Symlinks are not allowed in artifact paths: {part}")
    if not target.resolve().is_relative_to(root.resolve()):
        raise SceneIndexError(f"Artifact escapes output directory: {relative}")
    return target


def _json_write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".write-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def _source_path(source: str | Path, allowed_roots: Iterable[str | Path]) -> Path:
    raw = str(source)
    if "://" in raw or "\x00" in raw:
        raise SceneIndexError("Only local file inputs are accepted; download separately with authorization")
    path = Path(source).expanduser()
    if path.is_symlink():
        raise SceneIndexError("The source file must not be a symlink")
    try:
        path = path.resolve(strict=True)
        roots = [Path(x).expanduser().resolve(strict=True) for x in allowed_roots]
    except OSError as exc:
        raise SceneIndexError(f"Source or allowed root does not exist: {exc}") from exc
    if not roots or not any(path.is_relative_to(root) for root in roots):
        raise SceneIndexError("Source is outside the explicitly allowed roots")
    if not path.is_file():
        raise SceneIndexError("Source must be a regular file")
    return path


def _ingest(source: Path, root: Path, config: SceneConfig) -> tuple[Path, str, int]:
    """Hash and copy the same descriptor, checking mutation before publication."""
    fd = os.open(source, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    temp_fd, name = tempfile.mkstemp(prefix=".ingest-", dir=root)
    temp = Path(name)
    try:
        with os.fdopen(fd, "rb") as src, os.fdopen(temp_fd, "wb") as dst:
            before = os.fstat(src.fileno())
            if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= config.max_source_bytes:
                raise SceneIndexError("Source is empty, non-regular, or exceeds max_source_bytes")
            digest = hashlib.sha256()
            size = 0
            for chunk in iter(lambda: src.read(1024 * 1024), b""):
                size += len(chunk)
                if size > config.max_source_bytes:
                    raise SceneIndexError("Source grew beyond max_source_bytes")
                digest.update(chunk)
                dst.write(chunk)
            after = os.fstat(src.fileno())
            signature = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
            if signature(before) != signature(after) or size != before.st_size:
                raise SceneIndexError("Source changed while being ingested; no index published")
            dst.flush()
            os.fsync(dst.fileno())
        sha = digest.hexdigest()
        stored = _safe_path(root, f"sources/{sha}/source.media")
        stored.parent.mkdir(parents=True, exist_ok=True)
        if stored.exists():
            if stored.stat().st_size != size or _sha(stored) != sha:
                raise SceneIndexError("Content-addressed source cache is corrupt; refusing to trust or overwrite it")
        else:
            os.replace(temp, stored)
        return stored, sha, size
    finally:
        temp.unlink(missing_ok=True)


def _run(args: list[str], *, cwd: Path, timeout: int) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SceneIndexError(f"{args[0]} did not complete: {exc}") from exc
    if result.returncode:
        raise SceneIndexError(f"{args[0]} exited {result.returncode}: {result.stderr[-3000:]}")
    return result


def _probe(source: Path, root: Path, config: SceneConfig) -> dict:
    raw = _run(["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe", "-format_whitelist", MEDIA_FORMATS,
                "-show_format", "-show_streams", "-of", "json", str(source)], cwd=root, timeout=config.timeout_seconds)
    try:
        data = json.loads(raw.stdout)
        video = next(s for s in data["streams"] if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic"))
        duration = float(video.get("duration", data.get("format", {}).get("duration", "nan")))
        numerator, denominator = video.get("avg_frame_rate", "0/1").split("/")
        fps = float(numerator) / float(denominator)
        start = float(video.get("start_time", 0))
        if not math.isfinite(duration) or duration <= 0 or not math.isfinite(start):
            raise ValueError("invalid duration/start time")
        if not math.isfinite(fps) or fps <= 0:
            raise ValueError("missing or invalid frame rate")
        return {"duration_seconds": duration, "container_duration_seconds": float(data.get("format", {}).get("duration", duration)),
                "stream_index": int(video["index"]), "stream_start_time": start,
                "width": int(video["width"]), "height": int(video["height"]),
                "codec": video.get("codec_name"), "average_frame_rate": video["avg_frame_rate"],
                "fps": fps, "time_base": video.get("time_base"), "probe": data}
    except (KeyError, ValueError, ZeroDivisionError, StopIteration) as exc:
        raise SceneIndexError(f"No usable timed video stream: {exc}") from exc


def parse_scene_scores(text: str) -> list[dict]:
    """Parse FFmpeg metadata print output, never captions or inferred labels."""
    candidates = []
    current = None
    for line in text.splitlines():
        header = re.search(r"frame:\s*(\d+)\s+pts:\s*(-?\d+)\s+pts_time:\s*([-+\d.eE]+)", line)
        if header:
            current = {"selected_frame": int(header[1]), "pts": int(header[2]), "time": float(header[3])}
        elif line.startswith("lavfi.scene_score=") and current is not None:
            score = float(line.split("=", 1)[1])
            if not math.isfinite(score) or not math.isfinite(current["time"]):
                raise SceneIndexError("Non-finite scene detection evidence")
            candidates.append({**current, "score": score})
            current = None
    return candidates


def partition_scenes(duration: float, candidates: list[dict], config: SceneConfig) -> tuple[list[dict], list[dict]]:
    """Keep strong separated cuts; label length-only boundaries explicitly."""
    config.validate()
    if not math.isfinite(duration) or duration <= 0:
        raise SceneIndexError("Video duration must be positive and finite")
    evidence = []
    for candidate in candidates:
        t, score = float(candidate["time"]), float(candidate["score"])
        if not math.isfinite(t) or not math.isfinite(score) or not 0 <= score <= 1:
            raise SceneIndexError("Invalid scene detection evidence")
        evidence.append({**candidate, "time": t, "score": score, "decision": "pending"})
    kept = []
    for item in sorted(evidence, key=lambda x: (-x["score"], x["time"])):
        t = item["time"]
        if item["score"] < config.threshold:
            item["decision"] = "below_threshold"
        elif t < config.min_seconds or duration - t < config.min_seconds:
            item["decision"] = "suppressed_short_edge"
        elif any(abs(t - other["time"]) < config.min_seconds - 1e-9 for other in kept):
            item["decision"] = "suppressed_near_stronger_cut"
        else:
            item["decision"] = "accepted_visual_cut"
            kept.append(item)
    kept.sort(key=lambda x: x["time"])
    boundaries = [{"time": 0.0, "reason": "video_start", "evidence": None}]
    boundaries.extend({"time": x["time"], "reason": "visual_cut", "evidence": {"score": x["score"], "threshold": config.threshold, "pts": x.get("pts")}} for x in kept)
    boundaries.append({"time": duration, "reason": "video_end", "evidence": None})
    split = []
    for left, right in zip(boundaries, boundaries[1:]):
        split.append(left)
        count = max(1, math.ceil((right["time"] - left["time"]) / config.max_seconds - 1e-12))
        for part in range(1, count):
            split.append({"time": left["time"] + (right["time"] - left["time"]) * part / count,
                          "reason": "max_duration_split", "evidence": None})
    split.append(boundaries[-1])
    scenes = []
    for number, (left, right) in enumerate(zip(split, split[1:]), 1):
        start, end = round(left["time"], 6), round(right["time"], 6)
        scenes.append({"id": f"scene-{number:04d}", "start": start, "end": end,
                       "duration": round(end - start, 6), "start_reason": left["reason"], "end_reason": right["reason"],
                       "detector_evidence": left["evidence"],
                       "short_source_exception": duration < config.min_seconds,
                       "semantic_status": "unverified", "provenance": {"rights_reviewed": False, "model_identity": None, "model_identity_status": "unverified"}})
    return scenes, sorted(evidence, key=lambda x: x["time"])


def _base_ffmpeg(source: Path, meta: dict, config: SceneConfig) -> list[str]:
    return ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-threads", str(config.threads),
            "-protocol_whitelist", "file,pipe", "-format_whitelist", MEDIA_FORMATS,
            "-i", str(source), "-map", f"0:{meta['stream_index']}", "-an", "-sn", "-dn", "-filter_threads", str(config.threads)]


def _detect(source: Path, meta: dict, generation: Path, config: SceneConfig) -> list[dict]:
    filters = f"setpts=PTS-STARTPTS,scale={config.detection_width}:-2,select='gte(scene,{config.threshold:.9f})',metadata=mode=print:file=scene-scores.txt"
    command = _base_ffmpeg(source, meta, config) + ["-vf", filters, "-f", "null", "-"]
    result = _run(command, cwd=generation, timeout=config.timeout_seconds)
    (generation / "detection.log").write_text(result.stderr, encoding="utf-8")
    scores = generation / "scene-scores.txt"
    return parse_scene_scores(scores.read_text(encoding="utf-8") if scores.exists() else "")


def _extract_keyframes(source: Path, meta: dict, scenes: list[dict], generation: Path, root: Path, config: SceneConfig) -> None:
    targets = []
    for scene in scenes:
        # Very short single-frame inputs use their first frame, not a nonexistent
        # midpoint. Normal scenes get evenly spaced interior samples.
        count = min(config.keyframes_per_scene, max(1, int(scene["duration"] * meta["fps"] / 2)))
        for i in range(count):
            t = scene["start"] + scene["duration"] * (i + 1) / (count + 1)
            t = max(scene["start"], min(t, meta["duration_seconds"] - 1 / meta["fps"]))
            targets.append((scene, round(t, 6)))
        scene["keyframes"] = []
    # All requests are resolved in one decode pass. Actual decoded timestamps
    # are recorded, so average fps is never used as a frame identity.
    terms = [f"gte(t,{t:.6f})*(isnan(prev_selected_t)+lt(prev_selected_t,{t:.6f}))" for _, t in targets]
    # FFmpeg expressions have a bounded parse depth. A flat a+b+c+... chain
    # fails on long videos; a balanced tree keeps depth logarithmic instead.
    while len(terms) > 1:
        terms = [f"({terms[i]}+{terms[i + 1]})" if i + 1 < len(terms) else terms[i] for i in range(0, len(terms), 2)]
    expression = terms[0]
    filters = f"setpts=PTS-STARTPTS,select='{expression}',scale={config.keyframe_width}:-2,metadata=mode=add:key=index.marker:value=1,metadata=mode=print:file=keyframe-times.txt"
    (generation / "keyframe-filter.txt").write_text(filters, encoding="utf-8")
    result = _run(_base_ffmpeg(source, meta, config) + ["-/filter:v", "keyframe-filter.txt", "-fps_mode", "vfr", "-q:v", "3", "-threads", str(config.threads), "frame-%05d.jpg"], cwd=generation, timeout=config.timeout_seconds)
    (generation / "keyframes.log").write_text(result.stderr, encoding="utf-8")
    headers = re.findall(r"frame:\s*\d+\s+pts:\s*-?\d+\s+pts_time:\s*([-+\d.eE]+)", (generation / "keyframe-times.txt").read_text())
    images = sorted(generation.glob("frame-*.jpg"))
    if len(images) != len(targets) or len(headers) != len(targets):
        raise SceneIndexError(f"Keyframe sampling incomplete: requested {len(targets)}, decoded {len(images)}, timestamps {len(headers)}; no index published")
    for (scene, requested), image, stamp in zip(targets, images, headers):
        actual = float(stamp)
        if not scene["start"] - 1e-5 <= actual < scene["end"] + 1e-5:
            raise SceneIndexError("Decoded keyframe is outside its source interval")
        scene["keyframes"].append({"time": actual, "requested_time": requested, "path": str(image.relative_to(root)), "sha256": _sha(image)})
    for scene in scenes:
        scene["keyframe_path"] = scene["keyframes"][len(scene["keyframes"]) // 2]["path"]


def _sheets(scenes: list[dict], generation: Path, root: Path, config: SceneConfig) -> list[dict]:
    try:
        from PIL import Image, ImageDraw, ImageOps
    except ImportError as exc:
        raise SceneIndexError("Contact sheets require Pillow (install the project's preview extra)") from exc
    sheets = []
    page_size = config.sheet_columns * config.sheet_rows
    width, height, label = 320, 180, 42
    for offset in range(0, len(scenes), page_size):
        batch = scenes[offset:offset + page_size]
        rows = math.ceil(len(batch) / config.sheet_columns)
        canvas = Image.new("RGB", (width * config.sheet_columns, (height + label) * rows), "#15191d")
        draw = ImageDraw.Draw(canvas)
        for i, scene in enumerate(batch):
            x, y = i % config.sheet_columns * width, i // config.sheet_columns * (height + label)
            with Image.open(_safe_path(root, scene["keyframe_path"])) as picture:
                thumb = ImageOps.contain(picture.convert("RGB"), (width, height))
                canvas.paste(thumb, (x + (width - thumb.width) // 2, y + (height - thumb.height) // 2))
            draw.text((x + 6, y + height + 3), f"{scene['id']}  {scene['start']:.2f} - {scene['end']:.2f}s", fill="white")
            draw.text((x + 6, y + height + 20), f"start: {scene['start_reason']}", fill="#b9c5cf")
        path = generation / f"contact-sheet-{len(sheets) + 1:03d}.jpg"
        canvas.save(path, quality=88)
        sheets.append({"path": str(path.relative_to(root)), "sha256": _sha(path), "scene_ids": [s["id"] for s in batch]})
    return sheets


def _cache_valid(index: dict, root: Path, digest: str, config: SceneConfig, tool_version: str) -> bool:
    try:
        if index["schema_version"] != SCHEMA or index["source"]["sha256"] != digest or index["config"] != asdict(config) or index["detector"]["ffmpeg_version"] != tool_version or index["detector"]["algorithm"] != ALGORITHM:
            return False
        if not index["scenes"] or not index["artifacts"]:
            return False
        for artifact in index["artifacts"]:
            path = _safe_path(root, artifact["path"])
            if not path.is_file() or path.stat().st_size != artifact["bytes"] or _sha(path) != artifact["sha256"]:
                return False
        if index["source"]["provenance"]["rights_reviewed"] is not False:
            return False
        for scene in index["scenes"]:
            if scene["semantic_status"] != "unverified" or scene["provenance"]["rights_reviewed"] is not False:
                return False
            for frame in scene["keyframes"]:
                if _sha(_safe_path(root, frame["path"])) != frame["sha256"]:
                    return False
            if scene["keyframe_path"] not in [f["path"] for f in scene["keyframes"]]:
                return False
        for sheet in index["contact_sheets"]:
            if _sha(_safe_path(root, sheet["path"])) != sheet["sha256"]:
                return False
        _safe_path(root, index["source"]["local_file"])
        return True
    except (KeyError, TypeError, ValueError, OSError, SceneIndexError):
        return False


def index_video(source: str | Path, out_dir: str | Path, *, allowed_roots: Iterable[str | Path], config: SceneConfig | None = None) -> dict:
    """Index an authorized local input. All returned artifact paths use out_dir.

    A source copy is content addressed, per-config results are verified before
    cache reuse, and index.json is published only after all outputs complete.
    This is a local single-user utility, not an untrusted-upload sandbox.
    """
    began = time.monotonic()
    config = config or SceneConfig()
    config.validate()
    source_path = _source_path(source, allowed_roots)
    raw_root = Path(out_dir).expanduser().absolute()
    if any(p.is_symlink() for p in [raw_root, *raw_root.parents]):
        raise SceneIndexError("Output directory must not traverse a symlink")
    root = raw_root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    lock = _safe_path(root, ".scene-index.lock")
    try:
        lock_fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise SceneIndexError("Another index job owns this output directory; if it crashed, verify it stopped before removing .scene-index.lock") from exc
    try:
        with os.fdopen(lock_fd, "w") as stream:
            stream.write(str(os.getpid()))
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            raise SceneIndexError("FFmpeg and ffprobe are required")
        tool_version = _run(["ffmpeg", "-version"], cwd=root, timeout=30).stdout.splitlines()[0]
        stored, digest, size = _ingest(source_path, root, config)
        key = hashlib.sha256(json.dumps({"algorithm": ALGORITHM, "config": asdict(config), "ffmpeg": tool_version}, sort_keys=True).encode()).hexdigest()[:20]
        cache_dir = _safe_path(root, f"indexes/{digest}/{key}")
        cache_dir.mkdir(parents=True, exist_ok=True)
        cached_file = _safe_path(root, cache_dir.relative_to(root) / "index.json")
        if cached_file.is_file():
            try:
                cached = json.loads(cached_file.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                cached = {}
            if _cache_valid(cached, root, digest, config, tool_version):
                cached["artifacts_base"] = str(root)
                cached["run"] = {"cache_hit": True, "elapsed_seconds": round(time.monotonic() - began, 3), "index_path": str(root / "index.json")}
                _json_write(_safe_path(root, "index.json"), cached)
                return cached
        meta = _probe(stored, root, config)
        generation = Path(tempfile.mkdtemp(prefix="generation-", dir=cache_dir))
        detected_at = time.monotonic()
        candidates = _detect(stored, meta, generation, config)
        scenes, evidence = partition_scenes(meta["duration_seconds"], candidates, config)
        detection_seconds = time.monotonic() - detected_at
        for scene in scenes:
            scene["source_id"] = "sha256:" + digest
        _json_write(generation / "probe.json", meta.pop("probe"))
        _json_write(generation / "cut-evidence.json", evidence)
        _extract_keyframes(stored, meta, scenes, generation, root, config)
        sheets = _sheets(scenes, generation, root, config)
        artifacts = [{"path": str(p.relative_to(root)), "bytes": p.stat().st_size, "sha256": _sha(p)} for p in sorted(generation.iterdir()) if p.is_file()]
        index = {"schema_version": SCHEMA, "created_at": datetime.now(timezone.utc).isoformat(),
                 "artifacts_base": str(root), "config": asdict(config),
                 "source": {"id": "sha256:" + digest, "sha256": digest, "bytes": size,
                            "original_path": str(source_path), "original_filename": source_path.name,
                            "local_file": str(stored.relative_to(root)), **meta,
                            "timestamp_basis": "seconds from first decoded video frame; add stream_start_time for original stream timestamps",
                            "provenance": {"rights_reviewed": False, "license": "unknown", "publication_authorized": False, "source_attribution_status": "unverified"}},
                 "detector": {"algorithm": ALGORITHM, "ffmpeg_version": tool_version,
                              "score": "FFmpeg select lavfi.scene_score on scaled pixels (0..1)",
                              "threshold": config.threshold, "detection_width": config.detection_width,
                              "suppression": "strongest-score-first non-maximum suppression using min_seconds, including source edges",
                              "captions_used": False, "semantic_model_used": False,
                              "detection_seconds": round(detection_seconds, 3),
                              "raw_candidate_count": len(evidence),
                              "accepted_visual_cuts": sum(e["decision"] == "accepted_visual_cut" for e in evidence),
                              "length_only_boundaries": sum(s["start_reason"] == "max_duration_split" for s in scenes),
                              "evidence_path": str((generation / "cut-evidence.json").relative_to(root))},
                 "scenes": scenes, "contact_sheets": sheets, "artifacts": artifacts,
                 "limitations": ["Pixel-change candidates are not verified editorial shots or semantic matches.",
                                 "Camera motion, UI animations, flashes, fades, and overlays can create false positives or missed cuts.",
                                 "Short cuts may be suppressed by min_seconds; long shots are split only for browsing and labeled max_duration_split.",
                                 "Model identity, on-screen content, rights, factual claims, and publication approval remain unverified.",
                                 "No OCR or subtitle time is used as semantic or provenance evidence."],
                 "run": {"cache_hit": False, "elapsed_seconds": round(time.monotonic() - began, 3), "index_path": str(root / "index.json")}}
        _json_write(cached_file, index)
        _json_write(_safe_path(root, "index.json"), index)
        return index
    finally:
        lock.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("--out", required=True)
    parser.add_argument("--allow-root", action="append", required=True, help="Explicit local input root; may repeat")
    parser.add_argument("--threshold", type=float, default=0.20)
    parser.add_argument("--min-seconds", type=float, default=1.0)
    parser.add_argument("--max-seconds", type=float, default=15.0)
    args = parser.parse_args()
    try:
        result = index_video(args.source, args.out, allowed_roots=args.allow_root,
                             config=SceneConfig(threshold=args.threshold, min_seconds=args.min_seconds, max_seconds=args.max_seconds))
    except SceneIndexError as exc:
        parser.exit(2, f"scene-index: {exc}\n")
    print(json.dumps({"index_path": result["run"]["index_path"], "source_sha256": result["source"]["sha256"],
                      "scenes": len(result["scenes"]), "visual_cuts": result["detector"]["accepted_visual_cuts"],
                      "length_only_boundaries": result["detector"]["length_only_boundaries"], **result["run"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
