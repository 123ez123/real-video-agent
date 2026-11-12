"""Offline reference matching regressions, with no rendering or network calls.

The OCR subprocess and Commons API are replaced with explicit test fixtures;
these tests do not claim to validate live discovery or OCR recognition quality.
"""

import copy
import hashlib
import io
import json
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from urllib.error import URLError
from urllib.parse import parse_qs, urlparse

try:
    import pytest
except ModuleNotFoundError:
    # Keep the documented stdlib-only test command usable. This module's
    # parametrized tests and fixtures must be run by pytest, not unittest.
    from unittest import SkipTest
    raise SkipTest("Reference matching tests require pytest; run python -m pytest tests")

from real_video_agent import footage_search, reference_montage, reference_ocr
from real_video_agent.core import PipelineError


def asset(identifier="clock", *, concepts=("clock",), start=0, end=90,
          max_total=90, path=None):
    return {
        "id": identifier,
        "concepts": list(concepts),
        "range": [start, end],
        "max_total": max_total,
        "path": path or f"/{identifier}.mp4",
        "credit": "Fixture creator",
        "source_url": f"https://example.com/{identifier}",
        "license": "CC-BY-4.0",
        "label": "Illustrative test footage",
    }


def caption(start, end, text="机械钟的齿轮"):
    return {"start": start, "end": end, "text": text}


def assert_complete_timeline(shots, total, max_shot=3):
    assert shots
    assert shots[0]["start"] == pytest.approx(0)
    assert shots[-1]["end"] == pytest.approx(total)
    assert sum(s["duration"] for s in shots) == pytest.approx(total)
    for previous, current in zip(shots, shots[1:]):
        assert current["start"] == pytest.approx(previous["end"])
    for shot in shots:
        assert 0 < shot["duration"] <= max_shot + 1e-9
        assert shot["duration"] == pytest.approx(shot["end"] - shot["start"])
        assert shot["source_end"] - shot["source_start"] == pytest.approx(shot["duration"])


@pytest.mark.parametrize("text, expected", [
    ("机 械\t钟", ["clock"]),
    ("齿\n轮", ["clock"]),
    ("同\u3000一\u00a0座", ["clock"]),
    ("B L E N D E R", ["blender"]),
    ("A P I 和 T o k e n", ["blender"]),
    ("三 维 建 模", ["blender"]),
    ("射 击 和 g O d O t", ["shooter"]),
    ("赛 车和 3 D 游 戏", ["racing"]),
    ("机械钟 Blender Godot 赛车 Blender", ["clock", "blender", "shooter", "racing"]),
    ("没有对应关键词", []),
])
def test_concepts_normalizes_whitespace_and_case(text, expected):
    assert reference_montage.concepts(text) == expected


@pytest.mark.parametrize("total, max_shot", [(60, 3), (9.75, 3), (7, 1.75)])
def test_plan_covers_total_duration_and_respects_shot_limit(total, max_shot):
    shots = reference_montage.build_plan([caption(0, total)], [asset()], total, max_shot)
    assert_complete_timeline(shots, total, max_shot)


@pytest.mark.parametrize("captions, total", [
    ([caption(0, 0.1), caption(0.1, 6)], 6),
    ([caption(0, 2.9), caption(2.9, 3.1), caption(3.1, 6)], 6),
    ([caption(0, 5.9), caption(5.9, 6)], 6),
    ([caption(0, 0.1)], 0.1),
])
def test_short_caption_boundaries_do_not_drop_timeline_ranges(captions, total):
    shots = reference_montage.build_plan(captions, [asset()], total)
    assert_complete_timeline(shots, total)


def test_plan_preserves_nonzero_source_offsets_and_never_repeats_ranges():
    assets = [asset("a", start=7, end=22, max_total=15), asset("b", start=2, end=20, max_total=18)]
    before = copy.deepcopy(assets)
    shots = reference_montage.build_plan([caption(0, 24)], assets, total=24)
    assert_complete_timeline(shots, 24)
    by_id = {a["id"]: a for a in assets}
    used = defaultdict(list)
    for shot in shots:
        source = by_id[shot["asset_id"]]
        assert source["range"][0] <= shot["source_start"] < shot["source_end"] <= source["range"][1]
        assert shot["reused_source_range"] is False
        used[shot["asset_id"]].append(shot)
    for source_id, source_shots in used.items():
        ordered = sorted(source_shots, key=lambda s: s["source_start"])
        for left, right in zip(ordered, ordered[1:]):
            assert left["source_end"] <= right["source_start"] + 1e-9
        assert sum(s["duration"] for s in ordered) <= by_id[source_id]["max_total"]
    assert assets == before


def test_same_source_under_different_ids_cannot_hide_repeated_ranges():
    assets = [asset("a", end=3, path="/same.mp4"), asset("alias", end=3, path="/same.mp4")]
    try:
        shots = reference_montage.build_plan([caption(0, 6)], assets, total=6)
    except PipelineError:
        return  # Rejecting ambiguous duplicate inputs is also safe.
    ordered = sorted(shots, key=lambda s: s["source_start"])
    for left, right in zip(ordered, ordered[1:]):
        assert left["source_end"] <= right["source_start"], "Different IDs reused the same source range"


def test_plan_enforces_per_asset_usage_budget():
    assets = [asset("limited", max_total=3), asset("remaining", max_total=6)]
    shots = reference_montage.build_plan([caption(0, 9)], assets, total=9)
    assert_complete_timeline(shots, 9)
    totals = defaultdict(float)
    for shot in shots:
        totals[shot["asset_id"]] += shot["duration"]
    assert dict(totals) == {"limited": 3, "remaining": 6}


@pytest.mark.parametrize("assets", [
    [],
    [asset(end=3)],
    [asset(max_total=3)],
    [asset(max_total=0)],
    [asset("a", max_total=3), asset("b", max_total=3)],
])
def test_insufficient_unused_footage_or_budget_fails_explicitly(assets):
    with pytest.raises(PipelineError, match="[Ff]ootage|[Ss]ource|[Bb]udget"):
        reference_montage.build_plan([caption(0, 9)], assets, total=9)


def test_context_carries_forward_and_substitution_is_disclosed():
    captions = [caption(0, 3, "B l e n d e r"), caption(3, 6, "继续看看结果"), caption(6, 9, "赛车游戏")]
    shots = reference_montage.build_plan(captions, [asset("blender", concepts=("blender",))], total=9)
    assert shots[0]["requested_concepts"] == ["blender"]
    assert shots[0]["match_method"] == "explicit narration keywords"
    assert shots[1]["requested_concepts"] == ["blender"]
    assert shots[1]["match_method"] == "contextual illustration"
    assert shots[2]["requested_concepts"] == ["racing"]
    assert "substitute" in shots[2]["match_method"]


def test_query_plan_uses_normalized_topics_and_retains_narration_evidence():
    captions = [caption(0, 2, "机 械 钟"), caption(2, 5, "Blender 赛 车"), caption(5, 8, "齿轮"), caption(8, 10, "无关键词")]
    queries = footage_search.query_plan(captions)
    assert [q["concept"] for q in queries] == ["clock", "blender", "racing"]
    assert queries[0]["narration_spans"] == [captions[0], captions[2]]
    assert all(q["query"] == footage_search.QUERIES[q["concept"]] for q in queries)


def mock_commons(monkeypatch, payload):
    data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    calls = []

    def urlopen(request, timeout):
        calls.append((request, timeout))
        return io.BytesIO(data)

    monkeypatch.setattr(footage_search.urllib.request, "urlopen", urlopen)
    return data, calls


def test_search_preserves_provenance_and_does_not_claim_rights_or_semantics(monkeypatch):
    pages = {
        "12": {"pageid": 12, "title": "File:Clock.webm", "imageinfo": [{
            "url": "https://upload.wikimedia.org/clock.webm",
            "descriptionurl": "https://commons.wikimedia.org/wiki/File:Clock.webm",
            "size": 42, "width": 1280, "height": 720, "duration": 10,
            "extmetadata": {"LicenseShortName": {"value": "CC BY 4.0"}, "LicenseUrl": {"value": "https://creativecommons.org/licenses/by/4.0/"}},
        }]},
        "13": {"pageid": 13, "title": "File:Clock.jpg", "imageinfo": [{"url": "https://upload.wikimedia.org/clock.jpg"}]},
        "14": {"pageid": 14, "title": "Missing info"},
    }
    raw, calls = mock_commons(monkeypatch, {"query": {"pages": pages}})
    query = "clock & action=delete 中文"
    found = footage_search.search(query, limit=2)
    assert len(found["results"]) == 1
    result = found["results"][0]
    assert result["rights_reviewed"] is False
    assert result["semantic_match_verified"] is False
    assert result["license"] == "CC BY 4.0"
    assert result["source_url"] == pages["12"]["imageinfo"][0]["descriptionurl"]
    assert found["response_sha256"] == hashlib.sha256(raw).hexdigest()
    params = parse_qs(urlparse(calls[0][0].full_url).query)
    assert params["action"] == ["query"]
    assert params["gsrsearch"] == [query]
    assert params["gsrlimit"] == ["2"]


def test_successful_empty_search_is_not_an_api_error(monkeypatch):
    mock_commons(monkeypatch, {"batchcomplete": ""})
    assert footage_search.search("no matches")["results"] == []


@pytest.mark.parametrize("payload", [
    {"error": {"code": "maxlag", "info": "Waiting for replication"}},
    {"error": {"code": "badvalue", "info": "Invalid search limit"}},
])
def test_http_200_api_errors_are_not_empty_success(monkeypatch, payload):
    mock_commons(monkeypatch, payload)
    with pytest.raises(PipelineError):
        footage_search.search("clock")


def test_search_enforces_response_size_limit(monkeypatch):
    mock_commons(monkeypatch, b"x" * 8_000_001)
    with pytest.raises(PipelineError, match="limit"):
        footage_search.search("clock")


def test_discover_records_transport_failure_without_mock_fallback(monkeypatch, tmp_path):
    def search(query):
        if query == footage_search.QUERIES["clock"]:
            raise URLError("fixture connection failure")
        return {"query": query, "results": []}

    monkeypatch.setattr(footage_search, "search", search)
    captions_file = tmp_path / "captions.json"
    captions_file.write_text(json.dumps({"captions": [caption(0, 3, "机械钟 Blender")]}))
    out = tmp_path / "searches.json"
    report = footage_search.discover(captions_file, out)
    assert [s["concept"] for s in report["searches"]] == ["blender"]
    assert len(report["errors"]) == 1
    assert report["errors"][0]["concept"] == "clock"
    assert "connection failure" in report["errors"][0]["error"]
    assert "no mock fallback" in report["errors"][0]["status"]
    assert json.loads(out.read_text(encoding="utf-8")) == report


def test_discover_records_api_error_instead_of_success(monkeypatch, tmp_path):
    mock_commons(monkeypatch, {"error": {"code": "maxlag", "info": "Replica unavailable"}})
    captions_file = tmp_path / "captions.json"
    captions_file.write_text(json.dumps({"captions": [caption(0, 3)]}))
    report = footage_search.discover(captions_file, tmp_path / "searches.json")
    assert report["searches"] == []
    assert len(report["errors"]) == 1


def test_discover_expands_queries_and_reports_unfilled_topics(monkeypatch, tmp_path):
    calls = []

    def search(query):
        calls.append(query)
        if query == footage_search.QUERIES["clock"]:
            raise PipelineError("fixture initial-query failure")
        results = [{"pageid": 1}] if query in footage_search.FALLBACK_QUERIES["clock"] else []
        return {"query": query, "results": results}

    monkeypatch.setattr(footage_search, "search", search)
    captions_file = tmp_path / "captions.json"
    captions_file.write_text(json.dumps({"captions": [caption(0, 3, "机械钟 赛车")]}))
    result = footage_search.discover(captions_file, tmp_path / "searches.json", expand=True)
    assert calls == ([footage_search.QUERIES["clock"]] + footage_search.FALLBACK_QUERIES["clock"]
                     + [footage_search.QUERIES["racing"]] + footage_search.FALLBACK_QUERIES["racing"])
    assert result["unfilled_concepts"] == ["racing"]
    assert result["errors"][0]["query"] == footage_search.QUERIES["clock"]
    assert any(s["concept"] == "clock" and s["results"] for s in result["searches"])


@pytest.mark.parametrize("payload", [b"not valid JSON", b"[]"])
def test_discover_records_malformed_response_as_error(monkeypatch, tmp_path, payload):
    mock_commons(monkeypatch, payload)
    captions_file = tmp_path / "captions.json"
    captions_file.write_text(json.dumps({"captions": [caption(0, 3)]}))
    report = footage_search.discover(captions_file, tmp_path / "searches.json")
    assert report["searches"] == []
    assert len(report["errors"]) == 1
    assert report["unfilled_concepts"] == ["clock"]


TSV_HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"


def tsv(*words):
    """Each word is (text, confidence, line number[, block number])."""
    return TSV_HEADER + "".join(
        f"5\t1\t{word[3] if len(word) > 3 else 1}\t1\t{word[2]}\t{i}\t0\t0\t20\t20\t{word[1]}\t{word[0]}\n"
        for i, word in enumerate(words, start=1)
    )


def mock_ocr(monkeypatch, documents):
    calls = []

    def extract_frames(command, **kwargs):
        pattern = Path(command[-1])
        for number in documents:
            (pattern.parent / f"frame-{number:04d}.png").write_bytes(b"fixture, never decoded")
        return SimpleNamespace(stdout="", stderr="", returncode=0)

    def tesseract(command, **kwargs):
        calls.append((command, kwargs))
        number = int(Path(command[1]).stem.split("-")[-1])
        return SimpleNamespace(stdout=documents.get(number, tsv(("旧的字幕内容", 95, 1))), stderr="", returncode=0)

    monkeypatch.setattr(reference_ocr, "run", extract_frames)
    monkeypatch.setattr(reference_ocr.subprocess, "run", tesseract)
    return calls


def test_ocr_tsv_filters_confidence_and_groups_words_into_lines(monkeypatch, tmp_path):
    document = tsv(("机", 90, 1), ("械", 80, 1), ("钟", 70, 1),
                   ("误识别的低分文字", 24.9, 1), ("", -1, 1),
                   ("一二", 99, 2), ("English only", 99, 3),
                   ("另一字幕", 30, 1, 2))
    calls = mock_ocr(monkeypatch, {1: document})
    result = reference_ocr.extract("reference.mp4", tmp_path, duration=0.5, tessdata="/fixture/tessdata")
    assert result["rows"] == [{"time": 0, "text": "机械钟", "confidence": 80}]
    assert result["captions"][0]["start"] == 0
    assert result["captions"][0]["end"] == 0.5
    assert result["review_required"] is True
    assert "not audio ASR" in result["method"]
    assert calls[0][1]["check"] is True
    assert calls[0][1]["env"]["OMP_THREAD_LIMIT"] == "1"
    assert json.loads((tmp_path / "ocr-captions.json").read_text(encoding="utf-8")) == result


def test_ocr_chooses_best_scoring_chinese_line(monkeypatch, tmp_path):
    mock_ocr(monkeypatch, {1: tsv(("机械钟", 90, 1), ("这里有更多的中文字", 80, 2))})
    result = reference_ocr.extract("reference.mp4", tmp_path, tessdata="/fixture/tessdata")
    assert result["rows"][0]["text"] == "这里有更多的中文字"


def test_ocr_merges_adjacent_similar_rows_using_highest_confidence(monkeypatch, tmp_path):
    mock_ocr(monkeypatch, {
        1: tsv(("这是机械钟的运动测试", 60, 1)),
        2: tsv(("这是机械钟的运动测验", 95, 1)),
        3: tsv(("这是机械钟的运动测验", 85, 1)),
    })
    result = reference_ocr.extract("reference.mp4", tmp_path, sample_fps=2, tessdata="/fixture/tessdata")
    assert [r["time"] for r in result["rows"]] == [0, 0.5, 1]
    assert result["captions"] == [{"start": 0, "end": 1.5, "last_sample": 1,
                                    "text": "这是机械钟的运动测验", "confidence": 95}]


def test_ocr_blank_frame_prevents_merging_across_missing_subtitles(monkeypatch, tmp_path):
    mock_ocr(monkeypatch, {1: tsv(("机械钟运动", 90, 1)), 2: tsv(), 3: tsv(("机械钟运动", 90, 1))})
    result = reference_ocr.extract("reference.mp4", tmp_path, tessdata="/fixture/tessdata")
    assert [(s["start"], s["end"]) for s in result["captions"]] == [(0, 0.5), (1, 1.5)]


def test_ocr_rerun_does_not_include_stale_frames(monkeypatch, tmp_path):
    (tmp_path / "frame-0003.png").write_bytes(b"stale frame from prior longer run")
    mock_ocr(monkeypatch, {1: tsv(("新的字幕内容", 90, 1))})
    result = reference_ocr.extract("reference.mp4", tmp_path, duration=0.5, tessdata="/fixture/tessdata")
    assert len(result["rows"]) == 1
    assert all(c["end"] <= 0.5 for c in result["captions"])
