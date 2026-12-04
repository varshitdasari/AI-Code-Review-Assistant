"""Repository and file indexing services used by GitHub push events and API."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import delete, select, update, func
from sqlalchemy.orm import Session

from app.config import settings
from app.database.models import (
    CodeChunk, CodeFile, CodeImport, CodeReference, CodeSymbol, Repository,
)
from app.integrations.github.auth import get_installation_token
from app.integrations.github.client import (
    get_compare_files, get_repository_file_content, get_repository_tree,
)
from app.services.embeddings import embed_texts
from code_intelligence.parser import detect_language, parse_source_file

logger = logging.getLogger(__name__)


def _get_or_create_repository(
    session: Session, github_repo_id: int, full_name: str, default_branch: str | None = None
) -> Repository:
    repository = session.scalar(
        select(Repository).where(Repository.github_repo_id == github_repo_id)
    )
    if repository is None:
        repository = Repository(
            github_repo_id=github_repo_id,
            full_name=full_name,
            default_branch=default_branch,
        )
        session.add(repository)
        session.flush()
    else:
        repository.full_name = full_name
        if default_branch:
            repository.default_branch = default_branch
    return repository


def _delete_code_file(session: Session, repository_id: int, path: str) -> bool:
    existing = session.scalar(
        select(CodeFile).where(
            CodeFile.repository_id == repository_id,
            CodeFile.path == path,
        )
    )
    if existing is None:
        return False
    session.delete(existing)
    session.flush()
    return True


def _index_one_file(
    session: Session,
    repository_id: int,
    path: str,
    content: str,
    blob_sha: str | None,
    commit_sha: str,
) -> dict:
    language = detect_language(path)
    if language is None:
        _delete_code_file(session, repository_id, path)
        return {"status": "skipped_unsupported", "path": path, "chunks": 0, "symbols": 0}

    byte_size = len(content.encode("utf-8"))
    if byte_size > settings.index_max_file_bytes:
        logger.warning("Skipping oversized file %s (%s bytes)", path, byte_size)
        _delete_code_file(session, repository_id, path)
        return {"status": "skipped_oversized", "path": path, "chunks": 0, "symbols": 0}

    parsed = parse_source_file(path, content, settings.ast_chunk_max_chars)
    if not parsed.chunks:
        _delete_code_file(session, repository_id, path)
        return {"status": "indexed_empty", "path": path, "chunks": 0, "symbols": 0}

    # Replacing one file is atomic inside the caller's transaction. The FK
    # cascade removes its previous chunks, symbols, imports and references.
    _delete_code_file(session, repository_id, path)
    code_file = CodeFile(
        repository_id=repository_id,
        path=path,
        blob_sha=blob_sha,
        language=parsed.language,
        size_bytes=byte_size,
        indexed_commit_sha=commit_sha,
        indexed_at=datetime.now(timezone.utc),
    )
    session.add(code_file)
    session.flush()

    embedding_inputs = [
        f"File: {path}\nLanguage: {parsed.language}\nSymbol: {chunk.qualified_name or 'module'}\n{chunk.content}"
        for chunk in parsed.chunks
    ]
    vectors = embed_texts(embedding_inputs)
    chunk_rows: list[CodeChunk] = []
    for index, (chunk, vector) in enumerate(zip(parsed.chunks, vectors, strict=True)):
        chunk_rows.append(CodeChunk(
            code_file_id=code_file.id,
            chunk_index=index,
            chunk_type=chunk.chunk_type,
            symbol_name=chunk.name,
            qualified_name=chunk.qualified_name,
            start_line=chunk.start_line,
            end_line=chunk.end_line,
            content=chunk.content,
            embedding=vector,
        ))
    session.add_all(chunk_rows)
    session.flush()

    chunk_id_by_index = {row.chunk_index: row.id for row in chunk_rows}
    symbols_by_qualified_name: dict[str, CodeSymbol] = {}
    symbol_rows: list[CodeSymbol] = []
    for symbol in parsed.symbols:
        row = CodeSymbol(
            code_file_id=code_file.id,
            chunk_id=chunk_id_by_index.get(symbol.chunk_index),
            name=symbol.name,
            qualified_name=symbol.qualified_name,
            symbol_type=symbol.symbol_type,
            signature=symbol.signature,
            start_line=symbol.start_line,
            end_line=symbol.end_line,
        )
        symbol_rows.append(row)
        symbols_by_qualified_name[symbol.qualified_name] = row
    session.add_all(symbol_rows)
    session.flush()

    import_rows = [CodeImport(
        code_file_id=code_file.id,
        module=item.module,
        imported_name=item.imported_name,
        alias=item.alias,
        line=item.line,
    ) for item in parsed.imports]
    session.add_all(import_rows)

    reference_rows = []
    for item in parsed.references:
        source_symbol = symbols_by_qualified_name.get(item.source_symbol_qualified_name or "")
        reference_rows.append(CodeReference(
            code_file_id=code_file.id,
            source_symbol_id=source_symbol.id if source_symbol else None,
            target_name=item.target_name,
            reference_type=item.reference_type,
            line=item.line,
        ))
    session.add_all(reference_rows)

    # PostgreSQL stores searchable tokens in a tsvector. The GIN index declared
    # on CodeChunk.search_vector accelerates the keyword branch of hybrid search.
    chunk_ids = [row.id for row in chunk_rows]
    session.execute(
        update(CodeChunk)
        .where(CodeChunk.id.in_(chunk_ids))
        .values(search_vector=func.to_tsvector("simple", CodeChunk.content))
    )
    return {
        "status": "indexed",
        "path": path,
        "chunks": len(chunk_rows),
        "symbols": len(symbol_rows),
        "imports": len(import_rows),
        "references": len(reference_rows),
        "syntax_errors": parsed.has_syntax_errors,
    }


def _resolve_repository_references(session: Session, repository_id: int) -> None:
    """Resolve unambiguous call names to symbol IDs within this repository.

    This first-pass resolver deliberately leaves ambiguous names unresolved.
    It avoids inventing a caller/callee edge when two files define the same name.
    """
    symbol_rows = session.execute(
        select(CodeSymbol.id, CodeSymbol.name)
        .join(CodeFile, CodeFile.id == CodeSymbol.code_file_id)
        .where(CodeFile.repository_id == repository_id)
    ).all()
    symbols_by_name: dict[str, list[int]] = {}
    for symbol_id, name in symbol_rows:
        symbols_by_name.setdefault(name, []).append(symbol_id)

    references = session.scalars(
        select(CodeReference)
        .join(CodeFile, CodeFile.id == CodeReference.code_file_id)
        .where(CodeFile.repository_id == repository_id)
    ).all()
    for reference in references:
        candidates = symbols_by_name.get(reference.target_name, [])
        reference.target_symbol_id = candidates[0] if len(candidates) == 1 else None


def _finalize_repository(session: Session, repository: Repository, commit_sha: str) -> None:
    _resolve_repository_references(session, repository.id)
    repository.last_indexed_sha = commit_sha
    repository.updated_at = datetime.now(timezone.utc)


def index_changed_files(
    *,
    repository_data: dict,
    commit_sha: str,
    changed_files: list[dict],
    file_content_loader,
) -> dict:
    """Apply a GitHub compare response (added/modified/removed/renamed files)."""
    github_repo_id = int(repository_data["id"])
    full_name = repository_data["full_name"]
    with SessionLocalContext() as session:
        repository = _get_or_create_repository(
            session, github_repo_id, full_name, repository_data.get("default_branch")
        )
        totals = {"indexed_files": 0, "removed_files": 0, "skipped_files": 0,
                  "chunks": 0, "symbols": 0, "imports": 0, "references": 0}
        file_results = []
        for changed in changed_files:
            status = changed.get("status", "modified")
            path = changed.get("filename") or changed.get("path")
            if not path:
                continue
            previous = changed.get("previous_filename")
            if previous:
                if _delete_code_file(session, repository.id, previous):
                    totals["removed_files"] += 1
            if status == "removed":
                if _delete_code_file(session, repository.id, path):
                    totals["removed_files"] += 1
                continue
            if not detect_language(path):
                _delete_code_file(session, repository.id, path)
                totals["skipped_files"] += 1
                continue
            size = changed.get("size")
            if size is not None and int(size) > settings.index_max_file_bytes:
                _delete_code_file(session, repository.id, path)
                totals["skipped_files"] += 1
                file_results.append({"status": "skipped_oversized", "path": path})
                continue
            content, blob_sha = file_content_loader(path, commit_sha)
            result = _index_one_file(
                session, repository.id, path, content, blob_sha or changed.get("sha"), commit_sha
            )
            file_results.append(result)
            if result["status"] == "indexed":
                totals["indexed_files"] += 1
                for key in ("chunks", "symbols", "imports", "references"):
                    totals[key] += result.get(key, 0)
            else:
                totals["skipped_files"] += 1
        _finalize_repository(session, repository, commit_sha)
        session.commit()
        return {**totals, "repository": full_name, "commit": commit_sha, "files": file_results}


class SessionLocalContext:
    """Tiny context adapter to keep the public service free of global session leaks."""
    def __enter__(self):
        from app.database.session import SessionLocal
        self.session = SessionLocal()
        return self.session

    def __exit__(self, exc_type, exc, tb):
        if exc_type:
            self.session.rollback()
        self.session.close()
        return False


def index_full_repository(
    *, full_name: str, github_repo_id: int, default_branch: str | None,
    commit_sha: str, tree_entries: list[dict], file_content_loader,
) -> dict:
    if len(tree_entries) > settings.index_max_repo_files:
        raise ValueError(
            f"Repository has {len(tree_entries)} tree entries; limit is {settings.index_max_repo_files}. "
            "Increase INDEX_MAX_REPO_FILES only after reviewing resource usage."
        )
    changed_files = []
    current_paths = set()
    for item in tree_entries:
        if item.get("type") != "blob":
            continue
        path = item.get("path", "")
        if not detect_language(path):
            continue
        current_paths.add(path)
        changed_files.append({
            "filename": path,
            "status": "added",
            "sha": item.get("sha"),
            "size": item.get("size", 0),
        })

    # A repeated full index must also remove source files deleted since the
    # previous index; otherwise old chunks would remain searchable.
    with SessionLocalContext() as session:
        existing_repository = session.scalar(
            select(Repository).where(Repository.github_repo_id == github_repo_id)
        )
        if existing_repository is not None:
            existing_paths = set(session.scalars(
                select(CodeFile.path).where(CodeFile.repository_id == existing_repository.id)
            ).all())
            for old_path in sorted(existing_paths - current_paths):
                changed_files.append({"filename": old_path, "status": "removed"})

    return index_changed_files(
        repository_data={
            "id": github_repo_id,
            "full_name": full_name,
            "default_branch": default_branch,
        },
        commit_sha=commit_sha,
        changed_files=changed_files,
        file_content_loader=file_content_loader,
    )


def process_push_event(payload: dict) -> dict:
    installation_id = (payload.get("installation") or {}).get("id")
    repository_data = payload.get("repository") or {}
    full_name = repository_data.get("full_name")
    repository_id = repository_data.get("id")
    before = payload.get("before")
    after = payload.get("after")
    if not all([installation_id, full_name, repository_id, after]):
        raise ValueError("Push payload is missing installation, repository or commit information")

    token = get_installation_token(int(installation_id))
    if (before and set(before) == {"0"}) or payload.get("forced") is True:
        # A first push or force-push can invalidate the old base history. Rebuild
        # from the new commit tree so removed files and rewritten history are handled.
        tree_payload = get_repository_tree(token, full_name, after)
        if tree_payload.get("truncated"):
            raise RuntimeError(
                "GitHub returned a truncated repository tree. Use a smaller repository or "
                "implement paginated tree traversal before indexing this repository."
            )
        return index_full_repository(
            full_name=full_name,
            github_repo_id=int(repository_id),
            default_branch=repository_data.get("default_branch"),
            commit_sha=after,
            tree_entries=tree_payload.get("tree", []),
            file_content_loader=lambda path, ref: get_repository_file_content(token, full_name, path, ref),
        )

    compare = get_compare_files(token, full_name, before, after)
    changed_files = compare.get("files") or []
    return index_changed_files(
        repository_data=repository_data,
        commit_sha=after,
        changed_files=changed_files,
        file_content_loader=lambda path, ref: get_repository_file_content(token, full_name, path, ref),
    )


def request_full_repository_index(full_name: str, installation_id: int, ref: str | None = None) -> dict:
    token = get_installation_token(int(installation_id))
    # Resolve a branch/tag name to a commit SHA before asking the Git Trees API.
    from app.integrations.github.client import get_commit_sha, get_repository
    repository_data = get_repository(token, full_name)
    resolved_ref = ref or repository_data.get("default_branch") or "HEAD"
    commit_sha = get_commit_sha(token, full_name, resolved_ref)
    tree_payload = get_repository_tree(token, full_name, commit_sha)
    if tree_payload.get("truncated"):
        raise RuntimeError("GitHub returned a truncated repository tree; full indexing was stopped.")
    return index_full_repository(
        full_name=full_name,
        github_repo_id=int(repository_data["id"]),
        default_branch=repository_data.get("default_branch"),
        commit_sha=commit_sha,
        tree_entries=tree_payload.get("tree", []),
        file_content_loader=lambda path, content_ref: get_repository_file_content(
            token, full_name, path, commit_sha
        ),
    )
