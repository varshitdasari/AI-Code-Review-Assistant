"""Redacted, idempotent persistence for accepted pull-request review results."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import PRReview, ReviewFinding

_PRIVATE_KEY_PATTERN = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.IGNORECASE | re.DOTALL,
)
_ASSIGNMENT_PATTERN = re.compile(
    r"(?i)\b(password|passwd|token|secret|api[_-]?key|client[_-]?secret)"
    r"(\s*[:=]\s*)(['\"]?)[^\s,;'\"]+\3"
)
_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{12,}")
_GITHUB_TOKEN_PATTERN = re.compile(
    r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"
)
_LONG_TOKEN_PATTERN = re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9_-]{40,}(?![A-Za-z0-9])")


def redact_text(value: Any, *, max_length: int = 4000) -> str | None:
    """Redact credential-like content before it reaches the database."""
    if value is None:
        return None
    text_value = str(value)
    text_value = _PRIVATE_KEY_PATTERN.sub("[REDACTED_PRIVATE_KEY]", text_value)
    text_value = _BEARER_PATTERN.sub("Bearer [REDACTED]", text_value)
    text_value = _GITHUB_TOKEN_PATTERN.sub("[REDACTED_TOKEN]", text_value)
    text_value = _ASSIGNMENT_PATTERN.sub(
        lambda match: f"{match.group(1)}{match.group(2)}{match.group(3)}[REDACTED]",
        text_value,
    )
    text_value = _LONG_TOKEN_PATTERN.sub("[REDACTED_TOKEN]", text_value)
    return text_value[:max_length]


def _as_datetime(value: Any, fallback: datetime | None = None) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return fallback or datetime.now(timezone.utc)


def save_review_run(session: Session, review_data: dict[str, Any]) -> PRReview:
    """Find or add one review for its repository/PR/head/delivery identity.

    A missing delivery ID is still idempotent for a given repository, PR and
    head SHA. The GitHub webhook controller already enforces delivery-level
    duplicate protection before this service is called.
    """
    repository = str(review_data["repository"])[:255]
    pr_number = int(review_data["pr_number"])
    head_sha = str(review_data["head_sha"])[:64]
    delivery_id = review_data.get("delivery_id")
    trigger_source = str(review_data.get("trigger_source") or "webhook").lower()
    if trigger_source not in {"webhook", "ci"}:
        trigger_source = "webhook"
    if delivery_id is not None:
        delivery_id = str(delivery_id)[:128]
        identity = PRReview.delivery_id == delivery_id
    else:
        identity = PRReview.delivery_id.is_(None)

    existing = session.scalar(
        select(PRReview).where(
            PRReview.repository == repository,
            PRReview.pr_number == pr_number,
            PRReview.head_sha == head_sha,
            identity,
        )
    )
    if existing is not None:
        return existing

    review = PRReview(
        repository=repository,
        pr_number=pr_number,
        pr_title=review_data.get("pr_title"),
        author=review_data.get("author"),
        base_ref=review_data.get("base_ref"),
        head_ref=review_data.get("head_ref"),
        head_sha=head_sha,
        trigger_source=trigger_source,
        status=review_data.get("status") or "processed",
        started_at=_as_datetime(review_data.get("started_at")),
        finished_at=_as_datetime(review_data.get("finished_at"))
        if review_data.get("finished_at") is not None else None,
        files_reviewed=max(0, int(review_data.get("files_reviewed") or 0)),
        comments_posted=max(0, int(review_data.get("comments_posted") or 0)),
        summary=redact_text(review_data.get("summary"), max_length=8000),
        delivery_id=delivery_id,
        created_at=_as_datetime(review_data.get("created_at")),
    )
    session.add(review)
    session.flush()
    return review


def save_findings(
    session: Session,
    review_id: int,
    findings: Iterable[Any],
    publication_results: dict[str, dict[str, Any]] | None = None,
) -> int:
    """Persist accepted findings only; never store full source files."""
    publication_results = publication_results or {}
    existing = session.scalars(
        select(ReviewFinding).where(ReviewFinding.review_id == review_id)
    ).all()
    seen = {
        (item.category, item.rule_id, item.file_path, item.line_number, item.title)
        for item in existing
    }
    inserted = 0

    for finding in findings:
        data = finding.model_dump() if hasattr(finding, "model_dump") else dict(finding)
        category = str(data.get("category") or "quality")[:32]
        rule_id = str(data.get("rule_id") or "UNKNOWN")[:128]
        file_path = str(data.get("file_path") or "")[:1024]
        line_number = max(1, int(data.get("line_number") or 1))
        title = str(redact_text(data.get("title"), max_length=512) or "Review finding")
        identity = (category, rule_id, file_path, line_number, title)
        if identity in seen:
            continue

        finding_id = str(data.get("finding_id") or "")
        publication = publication_results.get(finding_id, {})
        published = bool(publication.get("published"))
        comment_url = publication.get("url")
        if comment_url:
            comment_url = str(comment_url)[:2048]

        session.add(ReviewFinding(
            review_id=review_id,
            category=category,
            rule_id=rule_id,
            title=title,
            severity=str(data.get("severity") or "medium").lower()[:16],
            confidence=float(data.get("confidence") or 0.0),
            file_path=file_path,
            line_number=line_number,
            evidence=redact_text(data.get("evidence"), max_length=2000),
            description=redact_text(data.get("description"), max_length=4000),
            comment_published=published,
            github_comment_url=comment_url,
        ))
        seen.add(identity)
        inserted += 1

    session.flush()
    return inserted
