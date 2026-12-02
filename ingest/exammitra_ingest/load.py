"""Idempotent Firestore loader for the `exammitra` database.

- Deterministic doc IDs (from model.py) → re-running the same file never duplicates.
- After each dataset load, documents whose IDs are no longer produced are deleted.
- Embeddings only for chunks whose content_hash changed.
- A load_runs entry + meta/status update per dataset; rejects go in the report.
"""

from __future__ import annotations

import datetime
import json

from google.cloud import firestore
from google.cloud.firestore_v1.vector import Vector

from . import config

_PHONE = __import__("re").compile(r"\d{10}")


def get_db():
    return firestore.Client(project=config.PROJECT_ID, database=config.DATABASE_ID)


def assert_no_phone(docs: dict, dataset: str):
    """No 10-digit numbers in any HUMAN-VISIBLE field. content_hash (sha256 hex)
    legitimately contains long digit runs, so it's excluded from the scan."""

    def scrub(o):
        if isinstance(o, dict):
            return {k: scrub(v) for k, v in o.items() if k != "content_hash"}
        if isinstance(o, list):
            return [scrub(v) for v in o]
        return o

    blob = json.dumps(scrub(docs), default=str)
    if _PHONE.search(blob):
        raise RuntimeError(f"10-digit number detected in {dataset} docs — refusing to load")


def load_collection(db, collection: str, docs: dict, dataset: str, rejects: list,
                    source_file: str) -> dict:
    """Upsert all docs (batched), delete stale ones, record run + status."""
    assert_no_phone(docs, dataset)
    now = datetime.datetime.now(datetime.timezone.utc)
    written = 0
    batch = db.batch()
    for i, (doc_id, doc) in enumerate(docs.items(), 1):
        doc = dict(doc)
        doc["loaded_at"] = now
        batch.set(db.collection(collection).document(doc_id), doc)
        written += 1
        if i % 400 == 0:
            batch.commit()
            batch = db.batch()
    batch.commit()

    # stale-delete: anything in the collection not in this load
    stale = [s.id for s in db.collection(collection).stream() if s.id not in docs]
    for i in range(0, len(stale), 400):
        b = db.batch()
        for doc_id in stale[i:i + 400]:
            b.delete(db.collection(collection).document(doc_id))
        b.commit()

    run = {"file": source_file, "dataset": dataset, "rows_in": written + len(rejects),
           "rows_loaded": written, "rows_rejected": len(rejects),
           "status": "ok" if not rejects else "ok_with_rejects",
           "report_uri": "", "loaded_at": now}
    db.collection("load_runs").document(f"{dataset}-{now.strftime('%Y%m%dT%H%M%S')}").set(run)
    db.collection("meta").document("status").set({dataset: {"last_updated": now,
                                                            "rows": written}}, merge=True)
    return {"dataset": dataset, "written": written, "stale_deleted": len(stale),
            "rejected": len(rejects)}


# -------------------------------------------------------------- embeddings
def embed_texts(texts: list[str]) -> list[list[float]]:
    import vertexai
    from vertexai.language_models import TextEmbeddingInput, TextEmbeddingModel

    vertexai.init(project=config.PROJECT_ID, location="us-central1")
    model = TextEmbeddingModel.from_pretrained(config.EMBED_MODEL)
    out = []
    for i in range(0, len(texts), 20):
        inputs = [TextEmbeddingInput(t, "RETRIEVAL_DOCUMENT") for t in texts[i:i + 20]]
        out += [e.values for e in model.get_embeddings(inputs, output_dimensionality=config.EMBED_DIM)]
    return out


def load_chunks(db, chunks: dict, source_file: str, skip_embed=False) -> dict:
    """Upsert chunks; embed only the ones whose content_hash changed."""
    assert_no_phone(chunks, "knowledge_chunks")
    now = datetime.datetime.now(datetime.timezone.utc)
    existing = {s.id: (s.to_dict() or {}).get("content_hash") for s in
                db.collection("knowledge_chunks").stream()}
    to_embed = [cid for cid, c in chunks.items()
                if existing.get(cid) != c["content_hash"]]
    vectors = {}
    if to_embed and not skip_embed:
        embs = embed_texts([chunks[cid]["content"] for cid in to_embed])
        vectors = dict(zip(to_embed, embs))

    batch = db.batch()
    n = 0
    for cid, c in chunks.items():
        doc = {**c, "loaded_at": now, "source_file": source_file}
        if cid in vectors:
            doc["embedding"] = Vector(vectors[cid])
            batch.set(db.collection("knowledge_chunks").document(cid), doc)
        else:
            # unchanged content: keep stored embedding, just refresh metadata
            doc.pop("embedding", None)
            batch.set(db.collection("knowledge_chunks").document(cid), doc, merge=True)
        n += 1
        if n % 300 == 0:
            batch.commit()
            batch = db.batch()
    batch.commit()

    stale = [s for s in existing if s not in chunks]
    for i in range(0, len(stale), 400):
        b = db.batch()
        for cid in stale[i:i + 400]:
            b.delete(db.collection("knowledge_chunks").document(cid))
        b.commit()

    db.collection("meta").document("status").set(
        {"knowledge_chunks": {"last_updated": now, "rows": n}}, merge=True)
    return {"dataset": "knowledge_chunks", "written": n, "embedded": len(vectors),
            "stale_deleted": len(stale), "rejected": 0}
