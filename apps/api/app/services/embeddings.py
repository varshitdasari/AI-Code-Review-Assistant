"""Small provider adapter for code/query embeddings.

The hashing provider is a deterministic, dependency-free development fallback.
It is lexical (token hashing), not a neural semantic embedding model. For
stronger natural-language/code semantics, select the OpenAI provider.
"""
from __future__ import annotations

import hashlib
import math
import re

import httpx

from app.config import settings


TOKEN_RE = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*|[0-9]+")


def _hashing_embedding(text: str, dimensions: int) -> list[float]:
    vector = [0.0] * dimensions
    tokens = TOKEN_RE.findall(text.lower())
    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "big") % dimensions
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vector[index] += sign
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0:
        return vector
    return [value / norm for value in vector]


def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    if settings.embedding_dimensions != 1536:
        raise ValueError(
            "This Phase 2 database schema uses VECTOR(1536). Set EMBEDDING_DIMENSIONS=1536."
        )

    if settings.embedding_provider == "hashing":
        return [_hashing_embedding(text, settings.embedding_dimensions) for text in texts]

    if settings.embedding_provider == "openai":
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is required when EMBEDDING_PROVIDER=openai")
        response = httpx.post(
            "https://api.openai.com/v1/embeddings",
            headers={
                "Authorization": f"Bearer {settings.openai_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": settings.openai_embedding_model,
                "input": texts,
                "dimensions": settings.embedding_dimensions,
            },
            timeout=60.0,
        )
        response.raise_for_status()
        payload = response.json()
        vectors = [row["embedding"] for row in sorted(payload["data"], key=lambda x: x["index"])]
        if len(vectors) != len(texts):
            raise RuntimeError("Embedding provider returned an unexpected number of vectors")
        return vectors

    raise ValueError(f"Unsupported embedding provider: {settings.embedding_provider}")


def embed_query(query: str) -> list[float]:
    return embed_texts([query])[0]
