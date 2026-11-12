"""Local Chinese text retrieval, never model-output or visual verification.

Only externally approved candidate IDs inside an explicit source/work scope are
embedded. This module cannot approve a source, recognize video pixels, establish
copyright, verify a factual statement, or establish which model made a work.
Missing dependencies/model files fail explicitly; there is no keyword fallback.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import math
from pathlib import Path
from typing import Protocol, Sequence


MODEL_ID = "BAAI/bge-small-zh-v1.5"
BASE_REVISION = "7999e1d3359715c523056ef9478215996d62a620"
ONNX_REPO = "Xenova/bge-small-zh-v1.5"
ONNX_REVISION = "75c43b069aac4d136ba6bc1122f995fedcfd2781"
MODEL_SHA256 = "15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc"
TOKENIZER_SHA256 = "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26"
QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章："
BOUNDARY = (
    "Cosine similarity is an uncalibrated text-retrieval score, not a probability. "
    "External source/work approval is a caller assertion, not verified here. "
    "No score verifies video pixels, claims, copyright, or original model outputs. "
    "All selections require contextual review; negation and numbers may be confused."
)


class SemanticMatchingError(RuntimeError):
    """An explicit failure, never a signal to substitute unrelated footage."""


class Encoder(Protocol):
    def encode(self, texts: Sequence[str], *, is_query: bool = False): ...


def _nonempty(value: str, field_name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise SemanticMatchingError(f"{field_name} must be nonempty text")


@dataclass(frozen=True)
class Candidate:
    candidate_id: str
    text: str
    source_id: str
    work_id: str
    model: str | None = None


@dataclass(frozen=True)
class MatchingScope:
    """Caller-supplied external approval, mandatory before any ranking.

    For real model-output selection, first run the existing provenance validator
    and bind candidate IDs to the reviewed source bytes and exact work. A model
    label in Candidate is not proof. For reference-caption retrieval, approval
    may cover just that transcription and does not authorize model-output claims.
    """
    allowed_source_ids: frozenset[str]
    allowed_work_ids: frozenset[str]
    approved_candidate_ids: frozenset[str]
    approval_record: str
    required_model: str | None = None

    def __post_init__(self):
        for name in ("allowed_source_ids", "allowed_work_ids", "approved_candidate_ids"):
            values = getattr(self, name)
            if not isinstance(values, frozenset) or not values:
                raise SemanticMatchingError(f"{name} must be a nonempty frozenset")
            for value in values:
                _nonempty(value, name)
        _nonempty(self.approval_record, "approval_record")
        if self.required_model is not None:
            _nonempty(self.required_model, "required_model")


@dataclass(frozen=True)
class MatchPolicy:
    # Operational heuristics only. These are NOT calibrated confidence cutoffs.
    min_similarity: float = 0.65
    min_margin: float = 0.06
    top_k: int = 5

    def __post_init__(self):
        if not math.isfinite(self.min_similarity) or not -1 <= self.min_similarity <= 1:
            raise SemanticMatchingError("min_similarity must be within [-1, 1]")
        if not math.isfinite(self.min_margin) or not 0 <= self.min_margin <= 2:
            raise SemanticMatchingError("min_margin must be within [0, 2]")
        if isinstance(self.top_k, bool) or not isinstance(self.top_k, int) or self.top_k < 1:
            raise SemanticMatchingError("top_k must be a positive integer")


@dataclass(frozen=True)
class RankedCandidate:
    candidate: Candidate
    similarity: float


@dataclass(frozen=True)
class RankingResult:
    ranked: tuple[RankedCandidate, ...]
    excluded: dict[str, str]
    decision: str
    top_margin: float | None
    eligible_count: int
    approval_record: str
    policy: MatchPolicy
    boundary: str = BOUNDARY
    provenance_verified: bool = field(default=False, init=False)
    score_is_probability: bool = field(default=False, init=False)


class OnnxChineseEncoder:
    """Pinned 24 MB int8 model, local-only ORT CPU, CLS + L2 normalization.

    Dependencies: numpy, onnxruntime, tokenizers. Uses local JSON tokenizer data,
    not Transformers, torch, remote Python code, downloads, or paid services.
    Inputs beyond max_tokens fail rather than silently discarding text.
    """
    def __init__(self, model_dir: str | Path, *, batch_size: int = 32,
                 threads: int = 2, max_tokens: int = 512, query_prefix: str = ""):
        for name, value, maximum in (("batch_size", batch_size, 1024),
                                     ("threads", threads, 256),
                                     ("max_tokens", max_tokens, 512)):
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
                raise SemanticMatchingError(f"{name} must be an integer in [1, {maximum}]")
        directory = Path(model_dir)
        for filename, expected in (("model_quantized.onnx", MODEL_SHA256),
                                   ("tokenizer.json", TOKENIZER_SHA256)):
            path = directory / filename
            if not path.is_file():
                raise SemanticMatchingError(f"Missing local model artifact: {path}")
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual != expected:
                raise SemanticMatchingError(f"SHA256 mismatch for pinned artifact: {filename}")
        try:
            import numpy as np
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise SemanticMatchingError(
                "Local semantic retrieval requires numpy, onnxruntime and tokenizers; "
                "no keyword fallback was used"
            ) from exc
        self.np = np
        self.batch_size = batch_size
        self.max_tokens = max_tokens
        if not isinstance(query_prefix, str):
            raise SemanticMatchingError("query_prefix must be a string")
        # Short narration-to-description matching defaults to symmetric encoding.
        # Use QUERY_PREFIX explicitly for the upstream short-query/passage mode.
        self.query_prefix = query_prefix
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.no_truncation()
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        try:
            self.session = ort.InferenceSession(
                str(directory / "model_quantized.onnx"), sess_options=options,
                providers=["CPUExecutionProvider"],
            )
        except Exception as exc:
            raise SemanticMatchingError(f"ONNX CPU model load failed: {exc}") from exc
        inputs = {item.name for item in self.session.get_inputs()}
        if inputs != {"input_ids", "attention_mask", "token_type_ids"}:
            raise SemanticMatchingError("Unexpected ONNX input schema")
        if "last_hidden_state" not in {item.name for item in self.session.get_outputs()}:
            raise SemanticMatchingError("Missing ONNX token embeddings")

    def encode(self, texts: Sequence[str], *, is_query: bool = False):
        if isinstance(texts, (str, bytes)):
            raise SemanticMatchingError("texts must be a sequence of strings, not one string")
        texts = list(texts)
        for text in texts:
            _nonempty(text, "embedding text")
        if not texts:
            return self.np.empty((0, 512), dtype=self.np.float32)
        output = []
        for start in range(0, len(texts), self.batch_size):
            batch = texts[start:start + self.batch_size]
            if is_query:
                batch = [self.query_prefix + text for text in batch]
            encoded = self.tokenizer.encode_batch(batch)
            if any(len(item.ids) > self.max_tokens for item in encoded):
                raise SemanticMatchingError(
                    f"Text exceeds {self.max_tokens} tokens including special/query tokens; "
                    "split it explicitly instead of silently truncating"
                )
            feed = {
                "input_ids": self.np.array([item.ids for item in encoded], dtype=self.np.int64),
                "attention_mask": self.np.array([item.attention_mask for item in encoded], dtype=self.np.int64),
                "token_type_ids": self.np.array([item.type_ids for item in encoded], dtype=self.np.int64),
            }
            try:
                hidden = self.session.run(["last_hidden_state"], feed)[0]
            except Exception as exc:
                raise SemanticMatchingError(f"ONNX embedding inference failed: {exc}") from exc
            vectors = hidden[:, 0, :]  # BGE uses CLS, not mean pooling.
            norms = self.np.linalg.norm(vectors, axis=1, keepdims=True)
            if not self.np.isfinite(vectors).all() or (norms <= 0).any():
                raise SemanticMatchingError("Invalid ONNX embedding values")
            output.append(vectors / norms)
        return self.np.concatenate(output, axis=0)


def rank_candidates(query: str, candidates: Sequence[Candidate], *,
                    scope: MatchingScope, encoder: Encoder,
                    policy: MatchPolicy | None = None) -> RankingResult:
    """Filter source/work/model/explicit approval first, then rank eligible text.

    The required scope has no permissive default. No-eligible-candidates returns
    explicitly without calling the encoder. Even a strong match only means a
    review candidate, never verified output or permission to render it.
    """
    _nonempty(query, "query")
    if not isinstance(scope, MatchingScope):
        raise SemanticMatchingError("An explicit externally approved MatchingScope is required")
    policy = policy or MatchPolicy()
    eligible, excluded, seen = [], {}, set()
    for candidate in candidates:
        for name in ("candidate_id", "text", "source_id", "work_id"):
            _nonempty(getattr(candidate, name), name)
        if candidate.candidate_id in seen:
            raise SemanticMatchingError(f"Duplicate candidate ID: {candidate.candidate_id}")
        seen.add(candidate.candidate_id)
        reason = None
        if candidate.source_id not in scope.allowed_source_ids:
            reason = "source_not_allowed"
        elif candidate.work_id not in scope.allowed_work_ids:
            reason = "work_not_allowed"
        elif candidate.candidate_id not in scope.approved_candidate_ids:
            reason = "candidate_not_externally_approved"
        elif scope.required_model is not None and (
            not isinstance(candidate.model, str)
            or candidate.model.strip().casefold() != scope.required_model.strip().casefold()
        ):
            reason = "model_version_mismatch"
        if reason:
            excluded[candidate.candidate_id] = reason
        else:
            eligible.append(candidate)
    if not eligible:
        return RankingResult((), excluded, "no_eligible_candidates", None, 0,
                             scope.approval_record, policy)
    try:
        import numpy as np
        query_vectors = np.asarray(encoder.encode([query], is_query=True), dtype=float)
        vectors = np.asarray(encoder.encode([c.text for c in eligible]), dtype=float)
        if (query_vectors.ndim != 2 or vectors.ndim != 2 or query_vectors.shape[0] != 1
                or vectors.shape[0] != len(eligible) or vectors.shape[1] == 0
                or query_vectors.shape[1] != vectors.shape[1]
                or not np.isfinite(query_vectors).all() or not np.isfinite(vectors).all()):
            raise SemanticMatchingError("Encoder returned invalid vector dimensions or values")
        norms = np.linalg.norm(vectors, axis=1)
        query_norm = np.linalg.norm(query_vectors[0])
        if (norms <= 0).any() or query_norm <= 0:
            raise SemanticMatchingError("Encoder returned a zero-length vector")
        scores = np.clip((vectors @ query_vectors[0]) / (norms * query_norm), -1, 1)
    except SemanticMatchingError:
        raise
    except Exception as exc:
        raise SemanticMatchingError(f"Semantic inference failed; no fallback used: {exc}") from exc
    ranked = sorted((RankedCandidate(c, float(s)) for c, s in zip(eligible, scores)),
                    key=lambda item: (-item.similarity, item.candidate.candidate_id))
    margin = ranked[0].similarity - ranked[1].similarity if len(ranked) > 1 else None
    if ranked[0].similarity < policy.min_similarity:
        decision = "weak_match_review_required"
    elif margin is None:
        decision = "single_candidate_review_required"
    elif margin < policy.min_margin:
        decision = "ambiguous_review_required"
    else:
        decision = "semantic_candidate_review_required"
    return RankingResult(tuple(ranked[:policy.top_k]), excluded, decision, margin,
                         len(eligible), scope.approval_record, policy)
