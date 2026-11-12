"""Optional external engine contracts. No claim these engines are installed.

No code is copied from OpenMontage/VideoSeek. Their AGPL obligations must be
reviewed independently if their code is later bundled/modified/deployed.
"""
import json
import math
from pathlib import Path
import urllib.error
import urllib.parse
import urllib.request
from .core import PipelineError, validate_asset


def normalize_videoseek_hits(reply):
    """Validate documented VideoSeek hits; retain exact source paths and offsets."""
    hits = reply.get("hits")
    if not isinstance(hits, list):
        raise PipelineError("VideoSeek response requires hits[]")
    result = []
    for hit in hits:
        try:
            start, end, score = float(hit["start_sec"]), float(hit["end_sec"]), float(hit["score"])
            path = hit["video_path"]
        except (KeyError, TypeError, ValueError) as e:
            raise PipelineError("Malformed VideoSeek hit") from e
        if not all(math.isfinite(n) for n in (start, end, score)) or not 0 <= start < end or not isinstance(path, str) or not path:
            raise PipelineError("Invalid VideoSeek range or path")
        result.append({"video_path": path, "source_start": start, "source_end": end,
                       "duration": end-start, "score": score, "provider": "videoseek"})
    return result


class VideoSeekClient:
    """Local opt-in adapter. Does not start, install or modify the external app."""
    def __init__(self, base_url="http://127.0.0.1:8765/api/v1"):
        p = urllib.parse.urlparse(base_url)
        if p.scheme != "http" or p.hostname not in ("127.0.0.1", "localhost", "::1") or p.username or p.password:
            raise PipelineError("VideoSeek adapter accepts only a local loopback API")
        self.base_url = base_url.rstrip("/")

    def request(self, path, body=None):
        req = urllib.request.Request(self.base_url+path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            # Do not send loopback API calls through an external HTTP proxy.
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=20) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 409:
                raise PipelineError("VideoSeek index_not_ready; build the real index before searching") from e
            if e.code == 503:
                raise PipelineError("VideoSeek engine_busy; try later") from e
            raise PipelineError(f"VideoSeek HTTP {e.code}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise PipelineError("VideoSeek local API unavailable; no keyword/mock fallback") from e

    def health(self):
        health = self.request("/health")
        if not health.get("index_ready"):
            raise PipelineError("VideoSeek index is not ready")
        return health

    def search(self, query, top_k=5):
        self.health()
        return normalize_videoseek_hits(self.request("/search", {"query": query, "query_type": "text", "mode": "chunk", "top_k": top_k}))


def rights_filter_hits(hits, assets):
    """Search relevance never grants rights. Every external hit must match a reviewed registry path."""
    approved = {}
    for a in assets:
        validate_asset(a)
        approved[str(Path(a.get("path", a["local_file"])).resolve())] = a
    accepted = []
    for h in hits:
        a = approved.get(str(Path(h["video_path"]).resolve()))
        if a:
            accepted.append({**h, "asset_id": a["id"], "source_url": a["source_url"], "license": a["license"]})
    return accepted
