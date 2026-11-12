"""Offline acquisition policy, provenance and motion regressions.

No external downloads, model calls, FFmpeg executions, or publication occur.
Fixture bytes are deliberately synthetic and do not prove real-video quality.
"""

import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

import numpy as np

try:
    import pytest
except ModuleNotFoundError:
    from unittest import SkipTest
    raise SkipTest("Acquisition tests require pytest; run python -m pytest tests")

from real_video_agent import footage_acquire as acquire
from real_video_agent.core import PipelineError


VIDEO = b"\x1aE\xdf\xa3synthetic test payload, never actually decoded"


def candidate(**changes):
    item = {
        "pageid": 1,
        "title": "File:Mechanical clock movement.webm",
        "download_url": "https://upload.wikimedia.org/wikipedia/commons/a/a1/Clock.webm",
        "source_url": "https://commons.wikimedia.org/wiki/File:Clock.webm",
        "license": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "artist_html": "Fixture author",
        "description_html": "<p>Mechanical movement of a pendulum clock.</p>",
        "size": len(VIDEO),
    }
    item.update(changes)
    return item


def write_search(tmp_path, items=None, concepts=("clock",)):
    path = tmp_path / "search.json"
    path.write_text(json.dumps({
        "query_plan": [{"concept": concept} for concept in concepts],
        "searches": [{"concept": concept, "results": items if items is not None else [candidate()]} for concept in concepts],
    }))
    return path


def cached_paths(directory, item):
    identifier = hashlib.sha256(item["download_url"].encode()).hexdigest()[:20]
    path = directory / (identifier + Path(urlparse(item["download_url"]).path).suffix.lower())
    return path, path.with_suffix(".fetch.json")


def evidence(item, raw=VIDEO, **changes):
    data = {"url": item["download_url"], "final_url": item["download_url"],
            "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "status": 200}
    data.update(changes)
    return data


@pytest.fixture
def media_stubs(monkeypatch):
    calls = {"fetch": [], "probe": [], "motion": [], "run": []}

    def fetch(url, **kwargs):
        calls["fetch"].append((url, kwargs))
        return VIDEO, evidence(candidate(download_url=url))

    def probe(path):
        calls["probe"].append(Path(path))
        return {"format": {"duration": "10"}, "streams": [{"codec_type": "video", "width": 640, "height": 360}]}

    def motion(path, duration):
        calls["motion"].append((Path(path), duration))
        return {"start": 1, "end": 6, "motion_score": 5, "method": "fixture frame differences"}

    def run(command, **kwargs):
        calls["run"].append(command)
        Path(command[-1]).write_bytes(b"fixture contact sheet")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(acquire, "fetch", fetch)
    monkeypatch.setattr(acquire, "probe", probe)
    monkeypatch.setattr(acquire, "motion_range", motion)
    monkeypatch.setattr(acquire, "run", run)
    return calls


@pytest.mark.parametrize("label", sorted(acquire.ACCEPTED_LABELS))
def test_candidate_policy_accepts_explicit_supported_metadata(label):
    assert acquire.candidate_policy(candidate(license=label)) == []


@pytest.mark.parametrize("field, value", [
    ("download_url", "http://upload.wikimedia.org/clip.webm"),
    ("download_url", "https://upload.wikimedia.org.attacker.example/clip.webm"),
    ("download_url", "https://127.0.0.1/clip.webm"),
    ("download_url", "https://user:secret@upload.wikimedia.org/clip.webm"),
    ("download_url", "https://upload.wikimedia.org:444/clip.webm"),
    ("source_url", "http://commons.wikimedia.org/wiki/File:Clock.webm"),
    ("source_url", "https://commons.wikimedia.org.attacker.example/wiki/File:Clock.webm"),
    ("source_url", "https://user:secret@commons.wikimedia.org/wiki/File:Clock.webm"),
    ("source_url", "https://commons.wikimedia.org:444/wiki/File:Clock.webm"),
    ("source_url", ""),
    ("license", "all rights reserved"),
    ("license", ""),
    ("license_url", ""),
    ("artist_html", ""),
    ("size", None),
    ("size", 0),
    ("size", -1),
    ("size", "42"),
    ("size", 3.5),
    ("size", True),
    ("size", 50_000_001),
])
def test_candidate_policy_rejects_invalid_source_host_license_or_size(field, value):
    assert acquire.candidate_policy(candidate(**{field: value})), (field, value)


def test_candidate_size_limit_is_inclusive():
    assert acquire.candidate_policy(candidate(size=50_000_000)) == []
    assert acquire.candidate_policy(candidate(size=100), max_bytes=99)


@pytest.mark.parametrize("concept, title, description", [
    ("racing", "File:Wild boar running in forest.webm", "TORCS search result"),
    ("racing", "File:Cell division and cytoplasm.webm", "SuperTuxKart search result"),
    ("racing", "File:Torch fire in the night.webm", "TORCS"),
    ("shooter", "File:Open air cinema.webm", "OpenArena gameplay"),
    ("blender", "File:Cell animation.webm", "Blender modeling introduction"),
    ("clock", "File:Stock market chart.webm", "clock mechanical movement"),
])
def test_approximate_search_titles_cannot_borrow_relevance_from_description(concept, title, description):
    searches = [{"concept": concept, "results": [candidate(title=title, description_html=description)]}]
    assert acquire.rank_candidates(searches, concept) == []


@pytest.mark.parametrize("concept, title", [
    ("clock", "File:Horloge en mouvement.webm"),
    ("clock", "File:Pendulum clock.webm"),
    ("blender", "File:Blender modeling introduction.webm"),
    ("shooter", "File:Xonotic gameplay.webm"),
    ("shooter", "File:Red Eclipse gameplay.webm"),
    ("racing", "File:TORCS benchmark.webm"),
    ("racing", "File:SuperTuxKart gameplay.webm"),
])
def test_relevant_titles_remain_candidates(concept, title):
    result = acquire.rank_candidates([{"concept": concept, "results": [candidate(title=title)]}], concept)
    assert len(result) == 1
    assert result[0]["concept"] == concept


def test_ranking_deduplicates_page_ids_prefers_evidence_then_smaller_files():
    basic = candidate(title="File:Clock.webm", description_html="", size=100)
    preferred = candidate(title="File:Mechanical movement clock.webm", description_html="", size=90)
    bigger = candidate(pageid=2, title=preferred["title"], description_html="", size=150,
                       download_url="https://upload.wikimedia.org/b.webm")
    other = candidate(pageid=3, title="File:Clock.webm", description_html="", size=1,
                      download_url="https://upload.wikimedia.org/c.webm")
    searches = [{"concept": "clock", "results": [basic, bigger, other]},
                {"concept": "clock", "results": [preferred]}]
    before = copy.deepcopy(searches)
    ranked = acquire.rank_candidates(searches, "clock")
    assert [item["pageid"] for item in ranked] == [1, 2, 3]
    assert ranked[0]["size"] == 90
    assert searches == before


def test_ranking_deduplicates_same_download_even_with_different_page_ids():
    items = [candidate(pageid=1), candidate(pageid=2)]
    ranked = acquire.rank_candidates([{"concept": "clock", "results": items}], "clock")
    assert len(ranked) == 1


def test_ranking_uses_download_identity_when_page_id_is_missing():
    item = candidate()
    del item["pageid"]
    ranked = acquire.rank_candidates([{"concept": "clock", "results": [item, dict(item)]}], "clock")
    assert len(ranked) == 1


@pytest.mark.parametrize("per_concept, max_bytes", [(0, 50), (3, 50), (1, 0), (1, -1), (1, 50_000_001)])
def test_acquisition_invalid_bounds_fail_before_reading_inputs(per_concept, max_bytes, tmp_path):
    with pytest.raises(PipelineError):
        acquire.acquire(tmp_path / "missing.json", tmp_path / "out", per_concept, max_bytes)


def test_acquisition_downloads_real_bytes_and_keeps_review_and_provenance_flags(media_stubs, tmp_path):
    source = write_search(tmp_path)
    result = acquire.acquire(source, tmp_path / "out")
    assert len(media_stubs["fetch"]) == 1
    assert media_stubs["fetch"][0][1]["max_bytes"] == 50_000_000
    assert result["publication_authorized"] is False
    assert result["visual_review_required"] is True
    assert result["search_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert result["unfilled_concepts"] == []
    item = result["downloaded"][0]
    assert Path(item["local_file"]).read_bytes() == VIDEO
    assert Path(item["contact_sheet"]).is_file()
    assert item["visual_reviewed"] is False
    assert item["rights_cleared_for_publication"] is False
    assert item["fetch_evidence"]["sha256"] == hashlib.sha256(VIDEO).hexdigest()
    assert json.loads((tmp_path / "out/acquisition.json").read_text()) == result


def test_policy_failure_never_fetches_and_marks_concept_unfilled(media_stubs, tmp_path):
    result = acquire.acquire(write_search(tmp_path, [candidate(size=1_600_000_000)]), tmp_path / "out")
    assert media_stubs["fetch"] == []
    assert result["downloaded"] == []
    assert result["rejected"][0]["reasons"]
    assert result["unfilled_concepts"] == ["clock"]


def test_corrupt_fresh_download_is_not_accepted_or_saved(media_stubs, monkeypatch, tmp_path):
    monkeypatch.setattr(acquire, "fetch", lambda *args, **kwargs: (b"<html>access denied</html>", {}))
    result = acquire.acquire(write_search(tmp_path), tmp_path / "out")
    assert result["downloaded"] == []
    assert "not supported video" in result["errors"][0]["error"]
    assert media_stubs["probe"] == []
    assert not list((tmp_path / "out").glob("*.webm"))


@pytest.mark.parametrize("width, height, duration, video_present", [
    (319, 180, 10, True), (320, 179, 10, True),
    (640, 360, 2.999, True), (640, 360, 900.001, True),
    (640, 360, 10, False),
])
def test_acquisition_rejects_unusable_media(media_stubs, monkeypatch, tmp_path, width, height, duration, video_present):
    monkeypatch.setattr(acquire, "probe", lambda path: {"format": {"duration": str(duration)},
                        "streams": [{"codec_type": "video", "width": width, "height": height}] if video_present else []})
    result = acquire.acquire(write_search(tmp_path), tmp_path / "out")
    assert result["downloaded"] == []
    assert result["errors"]
    assert media_stubs["motion"] == []


def test_valid_ordinary_cache_skips_download_and_verifies_checksum(media_stubs, tmp_path):
    source = write_search(tmp_path)
    directory = tmp_path / "out"
    first = acquire.acquire(source, directory)
    second = acquire.acquire(source, directory)
    assert len(media_stubs["fetch"]) == 1
    assert second["downloaded"][0]["local_file"] == first["downloaded"][0]["local_file"]
    Path(first["downloaded"][0]["local_file"]).write_bytes(b"tampered cache")
    third = acquire.acquire(source, directory)
    assert third["downloaded"] == []
    assert "checksum" in third["errors"][0]["error"].lower()
    assert len(media_stubs["fetch"]) == 1


def test_cache_evidence_must_bind_to_requested_download_url(media_stubs, tmp_path):
    item = candidate()
    directory = tmp_path / "out"
    directory.mkdir()
    path, evidence_path = cached_paths(directory, item)
    path.write_bytes(VIDEO)
    evidence_path.write_text(json.dumps(evidence(item, url="https://upload.wikimedia.org/unrelated.webm")))
    result = acquire.acquire(write_search(tmp_path), directory)
    assert result["downloaded"] == []
    assert result["errors"]
    assert media_stubs["fetch"] == []


@pytest.mark.parametrize("with_evidence", [False, True])
def test_video_cache_symlink_cannot_read_or_overwrite_an_outside_file(media_stubs, tmp_path, with_evidence):
    item = candidate()
    directory = tmp_path / "out"
    directory.mkdir()
    outside = tmp_path / "outside.webm"
    sentinel = b"outside file must remain unchanged"
    outside.write_bytes(sentinel)
    path, evidence_path = cached_paths(directory, item)
    path.symlink_to(outside)
    if with_evidence:
        evidence_path.write_text(json.dumps(evidence(item, raw=sentinel)))
    result = acquire.acquire(write_search(tmp_path), directory)
    assert outside.read_bytes() == sentinel, "Acquisition followed a cache symlink and overwrote another file"
    assert result["downloaded"] == []
    assert result["errors"]
    assert media_stubs["probe"] == []


def test_contact_sheet_symlink_cannot_overwrite_an_outside_file(media_stubs, tmp_path):
    directory = tmp_path / "out"
    directory.mkdir()
    item = candidate()
    identifier = hashlib.sha256(item["download_url"].encode()).hexdigest()[:20]
    outside = tmp_path / "outside.jpg"
    outside.write_bytes(b"preserve external image")
    (directory / f"{identifier}-contact.jpg").symlink_to(outside)
    result = acquire.acquire(write_search(tmp_path), directory)
    assert outside.read_bytes() == b"preserve external image"
    assert result["downloaded"] == []
    assert result["errors"]


def test_evidence_temporary_symlink_cannot_overwrite_an_outside_file(media_stubs, tmp_path):
    directory = tmp_path / "out"
    directory.mkdir()
    _, evidence_path = cached_paths(directory, candidate())
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"preserve external document")
    evidence_path.with_suffix(evidence_path.suffix + ".tmp").symlink_to(outside)
    result = acquire.acquire(write_search(tmp_path), directory)
    assert outside.read_bytes() == b"preserve external document"
    assert result["downloaded"] == []
    assert result["errors"]


def write_known(tmp_path, local_file, item, **changes):
    entry = {"local_source": str(local_file), "source_page": item["source_url"],
             "download_url": item["download_url"], "sha256": hashlib.sha256(VIDEO).hexdigest()}
    entry.update(changes)
    path = tmp_path / "known.json"
    path.write_text(json.dumps({"assets": [entry]}))
    return path


def test_verified_existing_large_source_is_reused_not_claimed_as_new_download(media_stubs, monkeypatch, tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.setattr(acquire, "ROOT", root)
    clip = root / "prior-transcode.webm"
    clip.write_bytes(VIDEO)
    item = candidate(size=1_600_000_000)
    known = write_known(tmp_path, f"{root.name}/prior-transcode.webm", item)
    result = acquire.acquire(write_search(tmp_path, [item]), tmp_path / "out", known_assets=known)
    assert len(result["downloaded"]) == 1
    assert media_stubs["fetch"] == []
    stored = result["downloaded"][0]
    assert stored["local_file"] == str(clip)
    assert stored["fetch_evidence"]["mode"] == "verified-existing-download"
    assert stored["fetch_evidence"]["sha256"] == hashlib.sha256(VIDEO).hexdigest()


@pytest.mark.parametrize("failure", ["outside", "symlink", "wrong-sha", "missing"])
def test_curated_cache_requires_safe_existing_path_and_correct_sha(media_stubs, monkeypatch, tmp_path, failure):
    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.setattr(acquire, "ROOT", root)
    outside = tmp_path / "outside.webm"
    outside.write_bytes(VIDEO)
    clip = root / "cached.webm"
    if failure == "symlink":
        clip.symlink_to(outside)
    elif failure != "missing":
        clip.write_bytes(VIDEO)
    item = candidate(size=1_600_000_000)
    known = write_known(tmp_path, outside if failure == "outside" else clip, item,
                        **({"sha256": "0" * 64} if failure == "wrong-sha" else {}))
    result = acquire.acquire(write_search(tmp_path, [item]), tmp_path / "out", known_assets=known)
    assert result["downloaded"] == []
    assert result["errors"]
    assert media_stubs["fetch"] == []
    assert media_stubs["probe"] == []


def sample_frames(count=20, pixels=14_400, amount=1):
    frames = np.zeros((count, 90, 160), dtype=np.uint8)
    for i in range(1, count, 2):
        frames[i].reshape(-1)[:pixels] = amount
    return frames.tobytes()


def motion_stub(monkeypatch, raw, returncode=0):
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=returncode, stdout=raw, stderr=b"fixture decode failure")

    monkeypatch.setattr("subprocess.run", run)
    return calls


@pytest.mark.parametrize("pixels, passes", [(0, False), (4319, False), (4320, True), (4321, True), (14_400, True)])
def test_motion_threshold_boundary(monkeypatch, pixels, passes):
    motion_stub(monkeypatch, sample_frames(pixels=pixels))
    if not passes:
        with pytest.raises(PipelineError, match="static|threshold"):
            acquire.motion_range("fixture.mp4", 10)
    else:
        result = acquire.motion_range("fixture.mp4", 10)
        assert result["motion_score"] >= 0.3
        assert 0 <= result["start"] < result["end"] <= 10
        assert "not semantic" in result["method"]


def test_motion_rejects_decoder_failure(monkeypatch):
    motion_stub(monkeypatch, sample_frames(), returncode=1)
    with pytest.raises(PipelineError, match="decode"):
        acquire.motion_range("fixture.mp4", 10)


@pytest.mark.parametrize("count", [0, 1, 3])
def test_motion_rejects_too_few_decodable_samples(monkeypatch, count):
    motion_stub(monkeypatch, sample_frames(count=count))
    with pytest.raises(PipelineError, match="sample"):
        acquire.motion_range("fixture.mp4", 10)


def test_motion_cannot_select_beyond_actual_decoded_sample_coverage(monkeypatch):
    motion_stub(monkeypatch, sample_frames(count=4))
    try:
        result = acquire.motion_range("truncated.mp4", 10)
    except PipelineError:
        return
    assert result["end"] <= 2, "Only 2 seconds of frames were decoded, not the claimed 10 seconds"


def test_motion_bounds_scan_and_selected_range(monkeypatch):
    calls = motion_stub(monkeypatch, sample_frames(count=360, amount=100))
    result = acquire.motion_range("long.mp4", 900, max_span=30)
    assert calls[0][calls[0].index("-t") + 1] == "180.0"
    assert result["end"] - result["start"] <= 30
    assert 0 <= result["start"] < result["end"] <= 180
    assert result["motion_score"] <= 40


def test_motion_rejects_short_candidate(monkeypatch):
    motion_stub(monkeypatch, sample_frames(count=6))
    with pytest.raises(PipelineError, match="short"):
        acquire.motion_range("short.mp4", 2.99)


def test_curated_cache_cannot_relabel_different_download_url(media_stubs, monkeypatch, tmp_path):
    root = tmp_path / 'repo'
    root.mkdir()
    monkeypatch.setattr(acquire, 'ROOT', root)
    clip = root / 'cached.webm'
    clip.write_bytes(VIDEO)
    item = candidate()
    known = write_known(tmp_path, clip, item, download_url='https://upload.wikimedia.org/different.webm')
    result = acquire.acquire(write_search(tmp_path), tmp_path / 'out', known_assets=known)
    assert result['downloaded'] == []
    assert 'URL mismatch' in result['errors'][0]['error']
    assert media_stubs['fetch'] == []
