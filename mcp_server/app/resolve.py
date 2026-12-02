"""Fuzzy entity resolution (aliases + rapidfuzz) and hybrid semantic search."""

from __future__ import annotations

import re

from rapidfuzz import fuzz, process

from .data import CACHE

_norm_re = re.compile(r"[\s\-_./]+")


def norm(s: str) -> str:
    return _norm_re.sub("", str(s or "").lower())


def resolve(kind: str, text: str):
    """→ (entity_key or None, suggestions list). kind: section|seating_group|department."""
    aliases = CACHE.get("aliases")
    n = norm(text)
    hit = aliases.get(n)
    if hit and hit.get("entity_type") == kind:
        return hit["entity_key"], []
    # fuzzy over alias keys of the right type
    keys = [k for k, v in aliases.items() if v.get("entity_type") == kind]
    best = process.extract(n, keys, scorer=fuzz.ratio, limit=5, score_cutoff=70)
    if best and best[0][1] >= 90:
        return aliases[best[0][0]]["entity_key"], []
    suggestions = sorted({aliases[k]["entity_key"] for k, _, _ in best})[:5]
    return None, suggestions


def resolve_branch(text: str) -> str | None:
    key, _ = resolve("department", text)
    if key:
        return key
    up = str(text or "").strip().upper()
    return up if up in ("CSE", "AIML", "ADS", "DAS", "ECE", "EEE", "ALL") else None


def keyword_score(query: str, text: str) -> float:
    return fuzz.token_set_ratio(query.lower(), text.lower()) / 100.0


def semantic_search(query: str, top_k: int = 6) -> list[dict]:
    """Firestore vector search + keyword fallback over cached chunk text."""
    results: dict[str, dict] = {}

    # --- vector (find_nearest) ---
    try:
        from google.cloud.firestore_v1.base_vector_query import DistanceMeasure
        from google.cloud.firestore_v1.vector import Vector
        import vertexai
        from vertexai.language_models import TextEmbeddingInput, TextEmbeddingModel

        vertexai.init(project=CACHE.db.project, location="us-central1")
        model = TextEmbeddingModel.from_pretrained("text-embedding-005")
        emb = model.get_embeddings([TextEmbeddingInput(query, "RETRIEVAL_QUERY")],
                                   output_dimensionality=768)[0].values
        vq = CACHE.db.collection("knowledge_chunks").find_nearest(
            vector_field="embedding", query_vector=Vector(emb),
            distance_measure=DistanceMeasure.COSINE, limit=top_k)
        for snap in vq.stream():
            d = snap.to_dict()
            results[snap.id] = {"id": snap.id, "title": d.get("title"),
                                "content": d.get("content"), "source": "vector"}
    except Exception:  # noqa: BLE001 — degrade to keyword-only
        pass

    # --- keyword over cached chunks (cheap; also merges with vector hits) ---
    chunks = {s.id: s.to_dict() for s in
              CACHE.db.collection("knowledge_chunks").select(
                  ["title", "content"]).stream()} if not results else {}
    pool = chunks or {}
    if pool:
        scored = sorted(pool.items(),
                        key=lambda kv: keyword_score(query, (kv[1].get("title") or "") + " " +
                                                     (kv[1].get("content") or "")),
                        reverse=True)[:top_k]
        for cid, d in scored:
            results.setdefault(cid, {"id": cid, "title": d.get("title"),
                                     "content": d.get("content"), "source": "keyword"})

    return list(results.values())[:top_k]
