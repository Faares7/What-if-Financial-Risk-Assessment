"""Search the contract library by meaning."""
import json
from functools import lru_cache
from typing import Optional

import chromadb
from chromadb.config import Settings

from app import config
from app.llm import embed
from app.rag.ingest import CHUNKS_PATH, COLLECTION


@lru_cache(maxsize=1)
def _collection():
    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR), settings=Settings(anonymized_telemetry=False))
    return client.get_collection(COLLECTION)


def search(query: str, k: int = 4, doc: Optional[str] = None) -> list[dict]:
    """Top-k clauses for a query, optionally limited to one document title."""
    res = _collection().query(
        query_embeddings=embed([f"search_query: {query}"]),
        n_results=k,
        where={"doc": doc} if doc else None,
    )
    hits = []
    for text, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
        hits.append({**meta, "text": text, "score": round(1 - dist, 4)})
    return hits


@lru_cache(maxsize=1)
def all_chunks() -> list[dict]:
    return json.loads(CHUNKS_PATH.read_text(encoding="utf-8"))
