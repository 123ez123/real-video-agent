"""Scene-index unit tests and real FFmpeg fixture tests (no network/model calls)."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from real_video_agent import scene_index as si


class PartitionTests(unittest.TestCase):
    def assert_partition(self, scenes, duration, config):
        self.assertAlmostEqual(scenes[0]["start"], 0)
        self.assertAlmostEqual(scenes[-1]["end"], duration, places=5)
        self.assertAlmostEqual(sum(s["duration"] for s in scenes), duration, places=5)
        for i, scene in enumerate(scenes):
            self.assertGreater(scene["duration"], 0)
            self.assertLessEqual(scene["duration"], config.max_seconds + 1e-6)
            if duration >= config.min_seconds:
                self.assertGreaterEqual(scene["duration"], config.min_seconds - 1e-6)
            if i:
                self.assertEqual(scenes[i - 1]["end"], scene["start"])

    def test_detects_only_evidence_above_threshold(self):
        cfg = si.SceneConfig()
        scenes, evidence = si.partition_scenes(8, [{"time": 2, "score": .01}, {"time": 4, "score": .7}], cfg)
        self.assertEqual(len(scenes), 2)
        self.assertEqual(scenes[1]["start"], 4)
        self.assertEqual(evidence[0]["decision"], "below_threshold")
        self.assertEqual(scenes[1]["detector_evidence"]["score"], .7)
        self.assert_partition(scenes, 8, cfg)

    def test_close_changes_keep_strongest_not_every_change(self):
        candidates = [{"time": t, "score": score} for t, score in [(2, .3), (2.4, .9), (2.6, .4), (5, .5)]]
        scenes, evidence = si.partition_scenes(8, candidates, si.SceneConfig())
        self.assertEqual([s["start"] for s in scenes], [0, 2.4, 5])
        self.assertEqual(sum(x["decision"] == "suppressed_near_stronger_cut" for x in evidence), 2)

    def test_short_edges_not_emitted(self):
        scenes, evidence = si.partition_scenes(8, [{"time": .2, "score": .9}, {"time": 7.8, "score": .9}], si.SceneConfig())
        self.assertEqual(len(scenes), 1)
        self.assertTrue(all(e["decision"] == "suppressed_short_edge" for e in evidence))

    def test_equal_scores_have_stable_chronological_tie_break(self):
        scenes, _ = si.partition_scenes(6, [{"time": 2.4, "score": .5}, {"time": 2, "score": .5}], si.SceneConfig())
        self.assertEqual(scenes[1]["start"], 2)

    def test_long_continuous_scene_splits_are_not_visual_cuts(self):
        cfg = si.SceneConfig(min_seconds=1, max_seconds=4)
        scenes, _ = si.partition_scenes(9, [], cfg)
        self.assertEqual([s["start_reason"] for s in scenes], ["video_start", "max_duration_split", "max_duration_split"])
        self.assertTrue(all(s["detector_evidence"] is None for s in scenes))
        self.assert_partition(scenes, 9, cfg)

    def test_adversarial_lengths_keep_exact_coverage(self):
        cfg = si.SceneConfig(min_seconds=1, max_seconds=2)
        for duration in (1, 1.01, 2, 2.01, 3.999, 8.333333):
            with self.subTest(duration=duration):
                scenes, _ = si.partition_scenes(duration, [], cfg)
                self.assert_partition(scenes, duration, cfg)

    def test_source_shorter_than_min_is_preserved_and_labeled(self):
        scenes, _ = si.partition_scenes(.05, [], si.SceneConfig())
        self.assertEqual(len(scenes), 1)
        self.assertTrue(scenes[0]["short_source_exception"])
        self.assertAlmostEqual(scenes[0]["duration"], .05)

    def test_bad_configuration_and_nonfinite_evidence_rejected(self):
        for cfg in (si.SceneConfig(threshold=float("nan")), si.SceneConfig(threshold=0),
                    si.SceneConfig(min_seconds=0), si.SceneConfig(max_seconds=1.5),
                    si.SceneConfig(keyframes_per_scene=6), si.SceneConfig(threads=True)):
            with self.subTest(cfg=cfg), self.assertRaises(si.SceneIndexError):
                cfg.validate()
        for duration in (0, -1, float("inf"), float("nan")):
            with self.assertRaises(si.SceneIndexError):
                si.partition_scenes(duration, [], si.SceneConfig())
        with self.assertRaises(si.SceneIndexError):
            si.partition_scenes(8, [{"time": 2, "score": float("nan")}], si.SceneConfig())

    def test_provenance_semantics_remain_unverified(self):
        scenes, _ = si.partition_scenes(4, [{"time": 2, "score": .8}], si.SceneConfig())
        for scene in scenes:
            self.assertEqual(scene["semantic_status"], "unverified")
            self.assertFalse(scene["provenance"]["rights_reviewed"])
            self.assertIsNone(scene["provenance"]["model_identity"])

    def test_parse_metadata_and_empty_candidates(self):
        text = "frame:0 pts:2048 pts_time:2\nlavfi.scene_score=0.800000\nframe:1 pts:3072 pts_time:3\nlavfi.scene_score=0.300000\n"
        parsed = si.parse_scene_scores(text)
        self.assertEqual([(r["time"], r["score"]) for r in parsed], [(2, .8), (3, .3)])
        self.assertEqual(si.parse_scene_scores(""), [])


class PathTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.inputs = self.root / "inputs"
        self.inputs.mkdir()
        self.source = self.inputs / "source.mp4"
        self.source.write_bytes(b"local media bytes")
        self.output = self.root / "output"
        self.output.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def test_source_outside_explicit_roots_rejected(self):
        with self.assertRaises(si.SceneIndexError):
            si._source_path(self.source, [self.output])
        with self.assertRaises(si.SceneIndexError):
            si._source_path(self.source, [])
        self.assertEqual(si._source_path(self.source, [self.inputs]), self.source.resolve())

    def test_url_and_symlink_source_rejected(self):
        with self.assertRaises(si.SceneIndexError):
            si._source_path("https://example.com/x.mp4", [self.inputs])
        alias = self.inputs / "alias.mp4"
        alias.symlink_to(self.source)
        with self.assertRaises(si.SceneIndexError):
            si._source_path(alias, [self.inputs])

    def test_parent_symlink_escape_rejected(self):
        (self.inputs / "escape").symlink_to(self.output, target_is_directory=True)
        external = self.output / "outside.mp4"
        external.write_bytes(b"outside")
        with self.assertRaises(si.SceneIndexError):
            si._source_path(self.inputs / "escape" / "outside.mp4", [self.inputs])

    def test_output_traversal_and_symlink_rejected(self):
        for unsafe in ("../source.mp4", "/tmp/source.mp4"):
            with self.assertRaises(si.SceneIndexError):
                si._safe_path(self.output, unsafe)
        (self.output / "escape").symlink_to(self.inputs, target_is_directory=True)
        with self.assertRaises(si.SceneIndexError):
            si._safe_path(self.output, "escape/overwrite.mp4")

    def test_ingest_same_bytes_share_identity_and_detect_corruption(self):
        stored, sha, size = si._ingest(self.source, self.output, si.SceneConfig())
        self.assertEqual(sha, hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual(size, self.source.stat().st_size)
        copy = self.inputs / "different-name.mp4"
        copy.write_bytes(self.source.read_bytes())
        again, digest, _ = si._ingest(copy, self.output, si.SceneConfig())
        self.assertEqual((stored, sha), (again, digest))
        stored.write_bytes(b"tampered")
        with self.assertRaises(si.SceneIndexError):
            si._ingest(self.source, self.output, si.SceneConfig())

    def test_ingest_does_not_overwrite_source(self):
        before = self.source.read_bytes()
        si._ingest(self.source, self.output, si.SceneConfig())
        self.assertEqual(self.source.read_bytes(), before)

    def test_file_size_limit_is_enforced(self):
        with self.assertRaises(si.SceneIndexError):
            si._ingest(self.source, self.output, si.SceneConfig(max_source_bytes=1))
        self.assertFalse(list(self.output.glob(".ingest-*")))

    def test_existing_lock_blocks_second_writer(self):
        (self.output / ".scene-index.lock").write_text("123")
        with self.assertRaises(si.SceneIndexError):
            si.index_video(self.source, self.output, allowed_roots=[self.inputs])
        self.assertEqual((self.output / ".scene-index.lock").read_text(), "123")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires real FFmpeg")
class FFmpegIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import PIL  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("Pillow required")
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.inputs = cls.root / "inputs"
        cls.inputs.mkdir()
        cls.source = cls.inputs / "hard cuts with spaces.mp4"
        args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
        for color in ("black", "white", "red"):
            args += ["-f", "lavfi", "-i", f"color=c={color}:s=160x90:r=10:d=2"]
        args += ["-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0", "-c:v", "libx264", "-threads", "1", str(cls.source)]
        subprocess.run(args, check=True, capture_output=True, timeout=30)
        cls.output = cls.root / "indexed"
        cls.result = si.index_video(cls.source, cls.output, allowed_roots=[cls.inputs])

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_actual_pixel_cuts_and_keyframes(self):
        result = self.result
        self.assertEqual([s["start"] for s in result["scenes"]], [0, 2, 4])
        self.assertEqual(result["detector"]["accepted_visual_cuts"], 2)
        self.assertEqual(result["detector"]["length_only_boundaries"], 0)
        self.assertFalse(result["detector"]["captions_used"])
        for scene in result["scenes"]:
            self.assertEqual(len(scene["keyframes"]), 3)
            for frame in scene["keyframes"]:
                self.assertGreaterEqual(frame["time"], scene["start"])
                self.assertLess(frame["time"], scene["end"])
                self.assertEqual(si._sha(self.output / frame["path"]), frame["sha256"])
        self.assertEqual(len(result["contact_sheets"]), 1)
        self.assertTrue((self.output / result["contact_sheets"][0]["path"]).is_file())

    def test_cache_rerun_does_not_decode(self):
        with mock.patch.object(si, "_detect", side_effect=AssertionError("cache must not decode")):
            result = si.index_video(self.source, self.output, allowed_roots=[self.inputs])
        self.assertTrue(result["run"]["cache_hit"])
        self.assertEqual(result["scenes"], self.result["scenes"])

    def test_cache_rejects_modified_frame_and_unsafe_reference(self):
        result = json.loads(json.dumps(self.result))
        result["scenes"][0]["keyframes"][0]["path"] = "../outside.jpg"
        self.assertFalse(si._cache_valid(result, self.output, result["source"]["sha256"], si.SceneConfig(), result["detector"]["ffmpeg_version"]))
        result = json.loads(json.dumps(self.result))
        result["scenes"][0]["keyframe_path"] = "../outside.jpg"
        self.assertFalse(si._cache_valid(result, self.output, result["source"]["sha256"], si.SceneConfig(), result["detector"]["ffmpeg_version"]))

    def test_configuration_change_does_not_reuse_cache(self):
        cfg = replace(si.SceneConfig(), max_seconds=2)
        result = si.index_video(self.source, self.output, allowed_roots=[self.inputs], config=cfg)
        self.assertFalse(result["run"]["cache_hit"])
        self.assertEqual(result["config"]["max_seconds"], 2)

    def test_invalid_source_does_not_publish_index_and_unlocks(self):
        source = self.inputs / "not-video.mp4"
        source.write_text("not a video")
        output = self.root / "invalid"
        with self.assertRaises(si.SceneIndexError):
            si.index_video(source, output, allowed_roots=[self.inputs])
        self.assertFalse((output / "index.json").exists())
        self.assertFalse((output / ".scene-index.lock").exists())

    def test_playlist_disguised_as_video_is_rejected(self):
        source = self.inputs / "playlist.mp4"
        source.write_text("#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nhttps://example.invalid/segment.ts\n#EXT-X-ENDLIST\n")
        with self.assertRaises(si.SceneIndexError):
            si.index_video(source, self.root / "playlist", allowed_roots=[self.inputs])

    def test_single_frame_video_and_no_detected_cut(self):
        source = self.inputs / "one-frame.mp4"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-f", "lavfi", "-i", "color=c=blue:s=160x90:r=10:d=0.1", "-c:v", "libx264", "-threads", "1", str(source)], check=True, capture_output=True, timeout=30)
        result = si.index_video(source, self.root / "short", allowed_roots=[self.inputs])
        self.assertEqual(len(result["scenes"]), 1)
        self.assertEqual(result["detector"]["raw_candidate_count"], 0)
        self.assertTrue(result["scenes"][0]["short_source_exception"])
        self.assertEqual(result["scenes"][0]["keyframes"][0]["time"], 0)


if __name__ == "__main__":
    unittest.main()
