"""Contract tests are synthetic; opt-in CPU tests execute the real pinned model."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest

from real_video_agent.semantic_matching import (
    Candidate, MatchPolicy, MatchingScope, OnnxChineseEncoder,
    SemanticMatchingError, rank_candidates,
)


class RecordingEncoder:
    """Test double, not model execution or retrieval-quality evidence."""
    def __init__(self, vectors=None):
        self.calls = []
        self.vectors = vectors or {"query": [1., 0.], "near": [2., 0.], "far": [0., 3.]}

    def encode(self, texts, *, is_query=False):
        self.calls.append((list(texts), is_query))
        return [self.vectors[text] for text in texts]


def scope(*ids, **kwargs):
    return MatchingScope(frozenset({"source"}), frozenset({"clock"}),
                         frozenset(ids or {"near", "far"}),
                         "synthetic-unit-test-review", **kwargs)


@unittest.skipUnless(importlib.util.find_spec("numpy"), "optional numpy dependency absent")
class SemanticContracts(unittest.TestCase):
    def test_source_work_and_review_filters_precede_embeddings(self):
        encoder = RecordingEncoder()
        candidates = [Candidate("near", "near", "source", "clock"),
                      Candidate("wrong-source", "query", "stock", "clock"),
                      Candidate("wrong-work", "query", "source", "racing"),
                      Candidate("unreviewed", "query", "source", "clock")]
        result = rank_candidates("query", candidates, scope=scope(), encoder=encoder)
        self.assertEqual(result.ranked[0].candidate.candidate_id, "near")
        self.assertEqual(encoder.calls, [(["query"], True), (["near"], False)])
        self.assertEqual(result.excluded, {"wrong-source": "source_not_allowed",
                                          "wrong-work": "work_not_allowed",
                                          "unreviewed": "candidate_not_externally_approved"})

    def test_wrong_model_version_is_not_ranked(self):
        encoder = RecordingEncoder()
        result = rank_candidates("query", [Candidate("near", "near", "source", "clock", "Model 1")],
                                 scope=scope(required_model="Model 2"), encoder=encoder)
        self.assertEqual(result.decision, "no_eligible_candidates")
        self.assertEqual(encoder.calls, [])
        self.assertEqual(result.excluded["near"], "model_version_mismatch")

    def test_perfect_similarity_is_not_verification_or_probability(self):
        candidates = [Candidate("near", "near", "source", "clock"),
                      Candidate("far", "far", "source", "clock")]
        result = rank_candidates("query", candidates, scope=scope(), encoder=RecordingEncoder())
        self.assertEqual(result.ranked[0].similarity, 1.)
        self.assertEqual(result.top_margin, 1.)
        self.assertEqual(result.decision, "semantic_candidate_review_required")
        self.assertFalse(result.provenance_verified)
        self.assertFalse(result.score_is_probability)
        self.assertIn("not a probability", result.boundary)

    def test_weak_and_ambiguous_are_explicit(self):
        candidates = [Candidate("near", "near", "source", "clock"),
                      Candidate("far", "far", "source", "clock")]
        ambiguous = RecordingEncoder({"query": [1., 0.], "near": [1., .01], "far": [1., .02]})
        result = rank_candidates("query", candidates, scope=scope(), encoder=ambiguous)
        self.assertEqual(result.decision, "ambiguous_review_required")
        weak = RecordingEncoder({"query": [1., 0.], "near": [.1, 1.], "far": [0., 1.]})
        result = rank_candidates("query", candidates, scope=scope(), encoder=weak)
        self.assertEqual(result.decision, "weak_match_review_required")

    def test_top_k_does_not_hide_margin(self):
        result = rank_candidates("query", [Candidate("near", "near", "source", "clock"),
                                            Candidate("far", "far", "source", "clock")],
                                 scope=scope(), encoder=RecordingEncoder(), policy=MatchPolicy(top_k=1))
        self.assertEqual(len(result.ranked), 1)
        self.assertEqual(result.top_margin, 1.)
        self.assertEqual(result.eligible_count, 2)

    def test_no_scope_or_empty_allowlist_is_not_permissive(self):
        with self.assertRaises(SemanticMatchingError):
            rank_candidates("query", [], scope=None, encoder=RecordingEncoder())
        with self.assertRaises(SemanticMatchingError):
            MatchingScope(frozenset(), frozenset({"clock"}), frozenset({"near"}), "review")

    def test_duplicate_ids_fail(self):
        candidate = Candidate("near", "near", "source", "clock")
        with self.assertRaisesRegex(SemanticMatchingError, "Duplicate"):
            rank_candidates("query", [candidate, candidate], scope=scope(), encoder=RecordingEncoder())

    def test_invalid_embeddings_fail_no_fallback(self):
        for vector in ([0., 0.], [float("nan"), 1.], [1.]):
            with self.subTest(vector=vector):
                with self.assertRaises(SemanticMatchingError):
                    rank_candidates("query", [Candidate("near", "near", "source", "clock")],
                                    scope=scope(), encoder=RecordingEncoder({"query": [1., 0.], "near": vector}))

    def test_inference_failure_fails_closed(self):
        class BrokenEncoder:
            def encode(self, *args, **kwargs):
                raise RuntimeError("model unavailable")
        with self.assertRaisesRegex(SemanticMatchingError, "no fallback"):
            rank_candidates("query", [Candidate("near", "near", "source", "clock")],
                            scope=scope(), encoder=BrokenEncoder())

    def test_missing_and_corrupt_artifacts_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(SemanticMatchingError, "Missing"):
                OnnxChineseEncoder(directory)
            Path(directory, "model_quantized.onnx").write_bytes(b"not a model")
            with self.assertRaisesRegex(SemanticMatchingError, "SHA256 mismatch"):
                OnnxChineseEncoder(directory)

    def test_invalid_policy_is_rejected(self):
        for kwargs in ({"min_similarity": float("nan")}, {"min_margin": -1}, {"top_k": 0}, {"top_k": True}):
            with self.subTest(kwargs=kwargs), self.assertRaises(SemanticMatchingError):
                MatchPolicy(**kwargs)


@unittest.skipUnless(os.environ.get("REAL_VIDEO_SEMANTIC_MODEL_DIR"),
                     "set REAL_VIDEO_SEMANTIC_MODEL_DIR to run real local model tests")
class RealChineseModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.encoder = OnnxChineseEncoder(os.environ["REAL_VIDEO_SEMANTIC_MODEL_DIR"])

    def test_real_chinese_paraphrase_outranks_unrelated_text(self):
        candidates = [Candidate("near", "齿轮相互啮合，带动时针正常转动。", "source", "clock"),
                      Candidate("far", "接口输入输出每百万词元的价格。", "source", "clock")]
        result = rank_candidates("机械计时装置能够准确走时", candidates,
                                 scope=scope(), encoder=self.encoder)
        self.assertEqual(result.ranked[0].candidate.candidate_id, "near")
        self.assertGreater(result.top_margin, .1)
        self.assertFalse(result.provenance_verified)

    def test_real_vectors_are_normalized_512_dimensional_cpu(self):
        import numpy as np
        embeddings = self.encoder.encode(["机械钟的指针在移动", "制作立体街区赛车游戏"])
        self.assertEqual(embeddings.shape, (2, 512))
        np.testing.assert_allclose(np.linalg.norm(embeddings, axis=1), [1., 1.], atol=1e-5)
        self.assertEqual(self.encoder.session.get_providers(), ["CPUExecutionProvider"])

    def test_real_oversize_text_fails_not_truncates(self):
        with self.assertRaisesRegex(SemanticMatchingError, "split it explicitly"):
            self.encoder.encode(["机械齿轮" * 200])


if __name__ == "__main__":
    unittest.main()
