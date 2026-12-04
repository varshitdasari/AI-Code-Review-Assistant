"""Reciprocal-rank fusion over pgvector similarity and PostgreSQL full text."""
from __future__ import annotations

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.database.models import (
    CodeChunk, CodeFile, CodeReference, CodeSymbol, Repository,
)
from app.services.embeddings import embed_query


def _chunk_payload(chunk: CodeChunk, path: str, language: str, score: float, sources: list[str]) -> dict:
    return {
        "chunk_id": chunk.id,
        "path": path,
        "language": language,
        "chunk_type": chunk.chunk_type,
        "symbol_name": chunk.symbol_name,
        "qualified_name": chunk.qualified_name,
        "start_line": chunk.start_line,
        "end_line": chunk.end_line,
        "content": chunk.content,
        "score": round(score, 6),
        "matched_by": sources,
    }


def hybrid_search(
    session: Session,
    repository: Repository,
    query: str,
    limit: int = 8,
    include_related: bool = True,
) -> dict:
    query_vector = embed_query(query)
    candidate_count = min(max(limit * 4, 20), 100)
    base = (
        select(CodeChunk, CodeFile.path, CodeFile.language)
        .join(CodeFile, CodeFile.id == CodeChunk.code_file_id)
        .where(CodeFile.repository_id == repository.id)
    )

    semantic_distance = CodeChunk.embedding.cosine_distance(query_vector)
    semantic_rows = session.execute(
        base.order_by(semantic_distance).limit(candidate_count)
    ).all()

    query_expression = func.plainto_tsquery("simple", query)
    text_rank = func.ts_rank_cd(CodeChunk.search_vector, query_expression)
    keyword_rows = session.execute(
        base.where(CodeChunk.search_vector.op("@@")(query_expression))
        .order_by(desc(text_rank))
        .limit(candidate_count)
    ).all()

    # Reciprocal Rank Fusion prevents raw vector distances and tsvector rank
    # values (which have different scales) from being mixed incorrectly.
    fused: dict[int, dict] = {}
    rrf_constant = 60
    for source, rows in (("vector", semantic_rows), ("keyword", keyword_rows)):
        for rank, row in enumerate(rows, start=1):
            chunk, path, language = row[0], row[1], row[2]
            item = fused.setdefault(chunk.id, {
                "chunk": chunk, "path": path, "language": language,
                "score": 0.0, "sources": [],
            })
            item["score"] += 1.0 / (rrf_constant + rank)
            item["sources"].append(source)

    ranked = sorted(fused.values(), key=lambda item: item["score"], reverse=True)[:limit]
    results = [
        _chunk_payload(item["chunk"], item["path"], item["language"], item["score"], item["sources"])
        for item in ranked
    ]

    related: list[dict] = []
    if include_related and results:
        selected_chunk_ids = [item["chunk_id"] for item in results]
        selected_symbols = session.scalars(
            select(CodeSymbol).where(CodeSymbol.chunk_id.in_(selected_chunk_ids))
        ).all()
        selected_symbol_ids = [symbol.id for symbol in selected_symbols]
        if selected_symbol_ids:
            caller_refs = session.scalars(
                select(CodeReference).where(CodeReference.target_symbol_id.in_(selected_symbol_ids))
            ).all()
            callee_refs = session.scalars(
                select(CodeReference).where(CodeReference.source_symbol_id.in_(selected_symbol_ids))
            ).all()
            related_symbol_ids: dict[int, str] = {}
            for ref in caller_refs:
                if ref.source_symbol_id:
                    related_symbol_ids[ref.source_symbol_id] = "caller"
            for ref in callee_refs:
                if ref.target_symbol_id:
                    related_symbol_ids[ref.target_symbol_id] = "callee"

            if related_symbol_ids:
                related_rows = session.execute(
                    select(CodeSymbol, CodeChunk, CodeFile.path, CodeFile.language)
                    .join(CodeChunk, CodeChunk.id == CodeSymbol.chunk_id)
                    .join(CodeFile, CodeFile.id == CodeSymbol.code_file_id)
                    .where(CodeSymbol.id.in_(list(related_symbol_ids)))
                ).all()
                seen: set[tuple[int, str]] = set()
                for symbol, chunk, path, language in related_rows:
                    relation = related_symbol_ids[symbol.id]
                    marker = (chunk.id, relation)
                    if marker in seen or chunk.id in selected_chunk_ids:
                        continue
                    seen.add(marker)
                    item = _chunk_payload(chunk, path, language, 0.0, [relation])
                    item["relationship"] = relation
                    item["relationship_to"] = symbol.qualified_name
                    related.append(item)

    return {
        "repository": repository.full_name,
        "query": query,
        "results": results,
        "related": related,
        "retrieval_method": "reciprocal_rank_fusion(vector + keyword)",
    }
