"""Phase 3 pull-request review orchestration.

Preserves the Phase 1 test marker, uses Phase 2 hybrid retrieval when available,
and publishes only findings grounded in added source lines.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from app.config import settings
from app.database.models import Repository
from app.database.session import SessionLocal
from app.integrations.github.auth import get_installation_token
from app.integrations.github.client import (
    get_pull_files,
    get_repository_file_content,
    post_inline_comment,
    upsert_pr_summary_comment,
)
from app.schemas.review import PRFileSummary, PRSummaryOutput, ReviewFinding, ReviewPassOutput
from app.services.critic_service import filter_false_positives
from app.services.retrieval_service import hybrid_search
from app.services.review_llm_client import run_review_pass, run_summary_pass
from app.services.static_prefilter import (
    ReviewFileContext,
    redact_line,
    redact_source,
    run_static_prefilter,
)
from app.services.suggestion_service import build_github_comment
from diff_parser import parse_added_lines

logger = logging.getLogger(__name__)


def _fallback_sparse_source(added_lines: list[Any]) -> str:
    """Keep changed-line positions even if GitHub cannot return the full file."""
    if not added_lines:
        return ""
    source_lines = [""] * max(item.line_number for item in added_lines)
    for item in added_lines:
        source_lines[item.line_number - 1] = item.content
    return "\n".join(source_lines)


def _load_review_files(
    token: str, full_name: str, commit_id: str, files: list[dict]
) -> tuple[list[ReviewFileContext], list[dict]]:
    contexts: list[ReviewFileContext] = []
    static_findings: list[ReviewFinding] = []
    processed = 0

    for file_info in files:
        if processed >= settings.review_max_files_per_pr:
            logger.warning("PR file review cap reached (%s)", settings.review_max_files_per_pr)
            break
        if file_info.get("status") == "removed":
            continue
        path = file_info.get("filename")
        patch = file_info.get("patch")
        if not path or not patch:
            # GitHub may omit patch text for binary or very large files. Without
            # a diff we cannot safely map a review comment to a new line.
            continue

        added_lines = parse_added_lines(patch)
        if not added_lines:
            continue

        try:
            source, _blob_sha = get_repository_file_content(token, full_name, path, commit_id)
        except Exception as exc:
            logger.info("Could not fetch PR-head source for %s: %s", path, type(exc).__name__)
            source = _fallback_sparse_source(added_lines)

        added_numbers = frozenset(item.line_number for item in added_lines)
        context = ReviewFileContext(
            path=path,
            language=_language_for_path(path),
            source=source,
            added_line_numbers=added_numbers,
        )
        contexts.append(context)
        static_findings.extend(run_static_prefilter(path, source, added_numbers))
        processed += 1

    return contexts, static_findings


def _language_for_path(path: str) -> str:
    try:
        from code_intelligence.parser import detect_language
        return detect_language(path) or "text"
    except Exception:
        return "text"


def _context_windows(context: ReviewFileContext, max_chars: int) -> list[dict[str, Any]]:
    lines = context.lines
    selected: set[int] = set()
    for changed_line in context.added_line_numbers:
        lower = max(1, changed_line - 18)
        upper = min(len(lines), changed_line + 18)
        selected.update(range(lower, upper + 1))

    output: list[dict[str, Any]] = []
    used = 0
    for number in sorted(selected):
        text = redact_line(lines[number - 1])
        row = {"line_number": number, "content": text}
        row_cost = len(text) + 40
        if used + row_cost > max_chars:
            break
        output.append(row)
        used += row_cost
    return output


def _retrieve_rag_context(full_name: str, query: str) -> list[dict[str, Any]]:
    """Fetch compact Phase 2 context; the review still works without an index."""
    if not query.strip():
        return []
    try:
        with SessionLocal() as session:
            repository = session.scalar(
                select(Repository).where(Repository.full_name == full_name)
            )
            if repository is None:
                return []
            result = hybrid_search(
                session=session,
                repository=repository,
                query=query[:1800],
                limit=settings.review_rag_context_limit,
                include_related=True,
            )
        compact: list[dict[str, Any]] = []
        for item in (result.get("results") or []) + (result.get("related") or []):
            compact.append({
                "path": item.get("path"),
                "start_line": item.get("start_line"),
                "end_line": item.get("end_line"),
                "relationship": item.get("relationship"),
                "content": redact_source(str(item.get("content") or ""))[:2500],
            })
        return compact[: settings.review_rag_context_limit * 2]
    except Exception as exc:
        logger.warning("Phase 2 RAG context unavailable for this review: %s", type(exc).__name__)
        return []


def _build_llm_input(
    contexts: list[ReviewFileContext],
    static_findings: list[ReviewFinding],
    rag_context: list[dict[str, Any]],
) -> dict[str, Any]:
    files_payload: list[dict[str, Any]] = []
    total_chars = 0
    for context in contexts:
        if total_chars >= settings.review_max_context_chars:
            break
        file_budget = min(
            settings.review_max_file_chars,
            settings.review_max_context_chars - total_chars,
        )
        windows = _context_windows(context, file_budget)
        file_payload = {
            "path": context.path,
            "language": context.language,
            "added_line_numbers": sorted(context.added_line_numbers),
            "source_context": windows,
        }
        files_payload.append(file_payload)
        total_chars += sum(len(row["content"]) + 40 for row in windows)

    return {
        "review_scope": "Only report findings on added lines listed for each file.",
        "files": files_payload,
        "static_candidates": [
            item.model_dump(exclude={"origin"}) for item in static_findings
        ],
        "related_repository_context": rag_context,
    }


def _run_llm_passes(input_data: dict[str, Any]) -> list[ReviewFinding]:
    if settings.review_llm_provider == "disabled":
        return []
    if settings.review_llm_provider != "openai":
        raise RuntimeError(f"Unsupported REVIEW_LLM_PROVIDER: {settings.review_llm_provider}")

    findings: list[ReviewFinding] = []
    for pass_name, expected_category, origin in (
        ("security", "security", "security_llm"),
        ("quality", "quality", "quality_llm"),
    ):
        result: ReviewPassOutput = run_review_pass(pass_name, input_data)
        for candidate in result.findings:
            if candidate.category != expected_category:
                continue
            findings.append(ReviewFinding(**candidate.model_dump(), origin=origin))
    return findings


def _post_phase1_marker_if_present(
    *, token: str, full_name: str, pull_number: int, commit_id: str,
    files: list[dict],
) -> int:
    """Keep the original Phase 1 smoke-test comment behaviour intact."""
    for file_info in files:
        patch = file_info.get("patch")
        path = file_info.get("filename")
        if not patch or not path:
            continue
        for added_line in parse_added_lines(patch):
            if settings.test_marker not in added_line.content:
                continue
            post_inline_comment(
                token=token,
                full_name=full_name,
                pull_number=pull_number,
                commit_id=commit_id,
                path=path,
                line=added_line.line_number,
                body=(
                    "**Phase 1 integration test:** The test marker was found on this newly "
                    "added line. This deterministic comment verifies GitHub inline-comment "
                    "placement; it is not an AI-generated code finding."
                ),
            )
            return 1
    return 0


WALKTHROUGH_MARKER = "<!-- ai-code-review-walkthrough -->"


def _build_fallback_summary(contexts: list[ReviewFileContext]) -> PRSummaryOutput:
    file_impacts = []
    for ctx in contexts[:15]:
        added_map = (
            getattr(ctx, "added_line_numbers", None)
            or getattr(ctx, "added_lines_by_number", None)
            or getattr(ctx, "added_lines", None)
        )
        if added_map:
            desc = f"Updates or adds {len(added_map)} line(s) in `{ctx.path}`."
        else:
            desc = f"Updates or adds code in `{ctx.path}`."
        file_impacts.append(
            PRFileSummary(
                file_path=ctx.path,
                what_it_does=desc,
                where_it_helps="Integrates with the repository modules touched by this pull request.",
            )
        )
    return PRSummaryOutput(
        purpose_summary=f"Pull request modifies {len(contexts)} file(s).",
        file_impacts=file_impacts,
        security_and_quality_verdict="Automated static and multi-pass review completed.",
    )

def _persist_review_safely(
    *,
    payload: dict[str, Any],
    pull_request: dict[str, Any],
    repository_name: str,
    pull_number: int,
    commit_id: str,
    review_started_at: datetime,
    contexts: list[ReviewFileContext],
    accepted_findings: list[ReviewFinding],
    published_comments: dict[str, dict[str, Any]],
    comments_posted: int,
    summary: PRSummaryOutput,
) -> None:
    """Persist review metadata after publication, never failing the review path."""
    persistence_session = None
    try:
        from app.services.review_persistence import save_findings, save_review_run

        pull_user = pull_request.get("user") or {}
        base_ref = (pull_request.get("base") or {}).get("ref")
        head_ref = (pull_request.get("head") or {}).get("ref")
        summary_text = "\n".join(
            part for part in (
                summary.purpose_summary,
                summary.security_and_quality_verdict,
            ) if part
        )
        with SessionLocal() as persistence_session:
            persisted_review = save_review_run(persistence_session, {
                "repository": repository_name,
                "pr_number": pull_number,
                "pr_title": pull_request.get("title"),
                "author": pull_user.get("login"),
                "base_ref": base_ref,
                "head_ref": head_ref,
                "head_sha": commit_id,
                "trigger_source": payload.get("trigger_source") or "webhook",
                "status": "processed",
                "started_at": review_started_at,
                "finished_at": datetime.now(timezone.utc),
                "files_reviewed": len(contexts),
                "comments_posted": comments_posted,
                "summary": summary_text,
                "delivery_id": payload.get("delivery_id"),
            })
            save_findings(
                persistence_session,
                persisted_review.id,
                accepted_findings,
                publication_results=published_comments,
            )
            persistence_session.commit()
    except Exception as exc:
        logger.exception(
            "Could not persist PR review; published GitHub comments are unchanged (%s)",
            type(exc).__name__,
        )
        if persistence_session is not None:
            try:
                persistence_session.rollback()
            except Exception:
                pass


def _build_pr_walkthrough_markdown(
    summary: PRSummaryOutput,
    accepted_findings: list[ReviewFinding],
) -> str:
    lines = [
        WALKTHROUGH_MARKER,
        "### AI Pull Request Walkthrough",
        "",
        f"**Overview:** {redact_line(summary.purpose_summary)}",
        "",
    ]
    if summary.file_impacts:
        lines.append("#### File-by-File Breakdown")
        for item in summary.file_impacts:
            lines.append(f"- **`{item.file_path}`**")
            lines.append(f"  - **What it does:** {redact_line(item.what_it_does)}")
            lines.append(f"  - **Where it helps:** {redact_line(item.where_it_helps)}")
        lines.append("")
    if accepted_findings:
        verdict = (
            f"**{len(accepted_findings)} verified issue(s)** flagged in inline review comments above. "
            f"{redact_line(summary.security_and_quality_verdict)}"
        )
    else:
        verdict = (
            "**No verified security or code-quality issues found.** "
            f"{redact_line(summary.security_and_quality_verdict)}"
        )
    lines.append("#### Security & Quality Verdict")
    lines.append(verdict)
    return "\n".join(lines)

def review_pull_request(payload: dict) -> int:
    """Review a PR using static, security, quality, critic and suggestion stages."""
    installation_id = (payload.get("installation") or {}).get("id")
    repository = payload.get("repository") or {}
    full_name = repository.get("full_name")
    pull_request = payload.get("pull_request") or {}
    pull_number = pull_request.get("number")
    commit_id = (pull_request.get("head") or {}).get("sha")
    if not all([installation_id, full_name, pull_number, commit_id]):
        raise ValueError("Webhook payload is missing installation, repository, PR or head SHA")

    review_started_at = datetime.now(timezone.utc)
    published_comments: dict[str, dict[str, Any]] = {}
    token = get_installation_token(int(installation_id))
    files = get_pull_files(token, full_name, int(pull_number))
    comments_posted = _post_phase1_marker_if_present(
        token=token,
        full_name=full_name,
        pull_number=int(pull_number),
        commit_id=commit_id,
        files=files,
    )

    contexts, static_findings = _load_review_files(
        token, full_name, commit_id, files
    )
    if not contexts:
        _persist_review_safely(
            payload=payload,
            pull_request=pull_request,
            repository_name=full_name,
            pull_number=int(pull_number),
            commit_id=commit_id,
            review_started_at=review_started_at,
            contexts=contexts,
            accepted_findings=[],
            published_comments=published_comments,
            comments_posted=comments_posted,
            summary=_build_fallback_summary(contexts),
        )
        return comments_posted

    query_terms = [finding.rule_id for finding in static_findings]
    query_terms.extend(context.path for context in contexts[:8])
    query = "Review changed code for security vulnerabilities and correctness: " + " ".join(query_terms)
    rag_context = (
        _retrieve_rag_context(full_name, query)
        if settings.review_llm_provider == "openai"
        else []
    )
    llm_input = _build_llm_input(contexts, static_findings, rag_context)

    try:
        llm_findings = _run_llm_passes(llm_input)
    except Exception:
        logger.exception("LLM review passes failed; continuing with static findings")
        llm_findings = []

    file_context_map = {context.path: context for context in contexts}
    accepted = filter_false_positives(
        [*static_findings, *llm_findings],
        file_context_map,
        use_llm_critic=settings.review_llm_provider == "openai",
    )

    for finding in accepted:
        if comments_posted >= settings.review_max_comments_per_pr:
            logger.warning("PR review comment cap reached (%s)", settings.review_max_comments_per_pr)
            break
        try:
            comment_result = post_inline_comment(
                token=token,
                full_name=full_name,
                pull_number=int(pull_number),
                commit_id=commit_id,
                path=finding.file_path,
                line=finding.line_number,
                body=build_github_comment(finding),
            )
            published_comments[finding.finding_id] = {
                "published": True,
                "url": (comment_result or {}).get("html_url"),
            }
            comments_posted += 1
        except Exception as exc:
            logger.warning(
                "Could not publish review finding %s (%s)",
                finding.finding_id,
                type(exc).__name__,
            )

    if settings.review_llm_provider == "openai":
        try:
            summary = run_summary_pass(llm_input)
        except Exception:
            time.sleep(1.5)
            try:
                summary = run_summary_pass(llm_input)
            except Exception:
                logger.warning("PR summary LLM pass unavailable; using deterministic walkthrough fallback")
                summary = _build_fallback_summary(contexts)
    else:
        summary = _build_fallback_summary(contexts)

    try:
        upsert_pr_summary_comment(
            token=token,
            full_name=full_name,
            pull_number=int(pull_number),
            body=_build_pr_walkthrough_markdown(summary, accepted),
            marker=WALKTHROUGH_MARKER,
        )
    except Exception as exc:
        logger.warning("Could not publish PR walkthrough comment (%s)", type(exc).__name__)

    # Persistence is deliberately best-effort: GitHub comments remain the
    # primary review output and must not be affected by a database write error.
    _persist_review_safely(
        payload=payload,
        pull_request=pull_request,
        repository_name=full_name,
        pull_number=int(pull_number),
        commit_id=commit_id,
        review_started_at=review_started_at,
        contexts=contexts,
        accepted_findings=accepted,
        published_comments=published_comments,
        comments_posted=comments_posted,
        summary=summary,
    )

    return comments_posted
