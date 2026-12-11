"""Protected CI trigger endpoint for the reusable GitHub Action."""
from __future__ import annotations

import hmac
import logging
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database.models import PRReview, ReviewFinding
from app.database.session import SessionLocal
from app.integrations.github.auth import create_app_jwt, get_installation_token
from app.integrations.github.client import github_headers
from app.schemas.ci import CIReviewAccepted, CIReviewRequest, CIReviewStatus

logger = logging.getLogger("code-review-assistant.ci")
router = APIRouter(prefix="/api/v1/ci", tags=["ci"])
_rate_lock = threading.Lock()
_rate_windows: dict[str, deque[float]] = defaultdict(deque)


def require_ci_secret(authorization: str | None = Header(default=None)) -> None:
    expected = settings.ci_trigger_secret
    if not expected:
        raise HTTPException(status_code=503, detail="CI trigger is not configured.")
    scheme, _, supplied = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing CI trigger credential.")


def _rate_limit(request: Request, key: str, limit: int, window_seconds: int = 60) -> None:
    client_ip = request.client.host if request.client else "unknown"
    bucket_key = f"{key}:{client_ip}"
    now = time.monotonic()
    with _rate_lock:
        bucket = _rate_windows[bucket_key]
        while bucket and now - bucket[0] > window_seconds:
            bucket.popleft()
        if len(bucket) >= limit:
            raise HTTPException(status_code=429, detail="CI review request rate limit exceeded.")
        bucket.append(now)
        if len(_rate_windows) > 2048:
            stale = [name for name, values in _rate_windows.items() if not values or now - values[-1] > window_seconds]
            for name in stale[:512]:
                _rate_windows.pop(name, None)


def validate_github_pull_request(repository: str, pull_number: int, expected_sha: str) -> tuple[int, dict]:
    """Confirm the GitHub App install, open PR, exact head SHA and fork policy."""
    try:
        app_jwt = create_app_jwt()
        headers = {
            "Authorization": f"Bearer {app_jwt}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        install_response = httpx.get(
            f"{settings.github_api_url}/repos/{repository}/installation",
            headers=headers,
            timeout=12.0,
        )
        if install_response.status_code == 404:
            raise HTTPException(status_code=403, detail="GitHub App is not installed for this repository.")
        install_response.raise_for_status()
        installation_id = install_response.json().get("id")
        if not isinstance(installation_id, int) or installation_id <= 0:
            raise HTTPException(status_code=403, detail="GitHub App installation could not be verified.")

        installation_token = get_installation_token(installation_id)
        pr_response = httpx.get(
            f"{settings.github_api_url}/repos/{repository}/pulls/{pull_number}",
            headers=github_headers(installation_token),
            timeout=12.0,
        )
        if pr_response.status_code == 404:
            raise HTTPException(status_code=404, detail="Pull request was not found or is not accessible.")
        pr_response.raise_for_status()
        pull_request = pr_response.json()
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("CI GitHub preflight failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=502, detail="GitHub could not verify this CI review request.") from exc

    if pull_request.get("state") != "open":
        raise HTTPException(status_code=409, detail="Pull request must be open.")
    head = pull_request.get("head") or {}
    base = pull_request.get("base") or {}
    actual_sha = str(head.get("sha") or "").lower()
    if actual_sha != expected_sha:
        raise HTTPException(status_code=409, detail="Pull request head SHA does not match the requested commit.")
    base_repository = (base.get("repo") or {}).get("full_name")
    if not base_repository or base_repository.lower() != repository.lower():
        raise HTTPException(status_code=400, detail="Pull request base repository does not match the request.")
    head_repository = (head.get("repo") or {}).get("full_name")
    is_fork = not head_repository or head_repository.lower() != repository.lower()
    if is_fork and not settings.ci_allow_forks:
        raise HTTPException(status_code=403, detail="Fork pull requests are disabled for CI reviews.")
    pull_request["number"] = pull_number
    return installation_id, pull_request


def _existing_review(session: Session, request_data: CIReviewRequest) -> PRReview | None:
    return session.scalar(
        select(PRReview)
        .where(
            func.lower(PRReview.repository) == request_data.repository.lower(),
            PRReview.pr_number == request_data.pull_number,
            PRReview.head_sha == request_data.head_sha,
        )
        .order_by(PRReview.started_at.desc(), PRReview.id.desc())
    )


def _create_or_get_review(request_data: CIReviewRequest, pull_request: dict) -> tuple[PRReview, bool]:
    with SessionLocal() as session:
        existing = _existing_review(session, request_data)
        if existing is not None:
            return existing, True
        now = datetime.now(timezone.utc)
        record = PRReview(
            repository=request_data.repository,
            pr_number=request_data.pull_number,
            pr_title=pull_request.get("title"),
            author=(pull_request.get("user") or {}).get("login"),
            base_ref=(pull_request.get("base") or {}).get("ref"),
            head_ref=(pull_request.get("head") or {}).get("ref"),
            head_sha=request_data.head_sha,
            trigger_source="ci",
            status="processing",
            started_at=now,
            files_reviewed=max(0, int(pull_request.get("changed_files") or 0)),
            comments_posted=0,
            delivery_id=None,
        )
        session.add(record)
        try:
            session.commit()
            session.refresh(record)
            return record, False
        except IntegrityError:
            session.rollback()
            existing = _existing_review(session, request_data)
            if existing is None:
                raise
            return existing, True


def process_ci_review(review_id: int, payload: dict, files_reviewed: int) -> None:
    """Run the existing Phase 3 review service in a FastAPI background task."""
    try:
        from app.services.review_service import review_pull_request

        comments_posted = review_pull_request(payload)
        final_status = "processed"
    except Exception as exc:
        logger.exception("CI review processing failed for review_id=%s (%s)", review_id, type(exc).__name__)
        comments_posted = 0
        final_status = "failed"

    with SessionLocal() as session:
        review = session.get(PRReview, review_id)
        if review is None:
            return
        review.status = final_status
        review.finished_at = datetime.now(timezone.utc)
        review.comments_posted = max(review.comments_posted or 0, comments_posted)
        review.files_reviewed = max(review.files_reviewed or 0, files_reviewed)
        # Raw exception strings are deliberately not persisted in the dashboard record.
        session.commit()


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


@router.post(
    "/review",
    response_model=CIReviewAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_ci_secret)],
)
def trigger_ci_review(
    request: Request,
    body: CIReviewRequest,
    background_tasks: BackgroundTasks,
) -> CIReviewAccepted:
    _rate_limit(request, "ci-trigger", limit=30)
    installation_id, pull_request = validate_github_pull_request(
        body.repository, body.pull_number, body.head_sha
    )
    review, duplicate = _create_or_get_review(body, pull_request)
    if not duplicate:
        payload = {
            "action": "synchronize",
            "repository": {"full_name": body.repository},
            "pull_request": pull_request,
            "installation": {"id": installation_id},
            "trigger_source": "ci",
            "delivery_id": None,
        }
        background_tasks.add_task(
            process_ci_review,
            review.id,
            payload,
            max(0, int(pull_request.get("changed_files") or 0)),
        )
    return CIReviewAccepted(
        review_id=review.id,
        status=review.status,
        repository=review.repository,
        pull_number=review.pr_number,
        head_sha=review.head_sha,
        duplicate=duplicate,
        message="An existing review for this commit was reused." if duplicate else "CI review accepted.",
    )


@router.get(
    "/review/{review_id}",
    response_model=CIReviewStatus,
    dependencies=[Depends(require_ci_secret)],
)
def get_ci_review_status(request: Request, review_id: int) -> CIReviewStatus:
    _rate_limit(request, "ci-status", limit=120)
    with SessionLocal() as session:
        review = session.get(PRReview, review_id)
        if review is None:
            raise HTTPException(status_code=404, detail="CI review was not found.")
        rows = session.execute(
            select(ReviewFinding.severity, func.count(ReviewFinding.id))
            .where(ReviewFinding.review_id == review_id)
            .group_by(ReviewFinding.severity)
        ).all()
        findings_by_severity = {str(severity): int(count) for severity, count in rows}
        return CIReviewStatus(
            review_id=review.id,
            repository=review.repository,
            pull_number=review.pr_number,
            head_sha=review.head_sha,
            trigger_source=review.trigger_source,
            status=review.status,
            started_at=_iso(review.started_at),
            finished_at=_iso(review.finished_at),
            comments_posted=review.comments_posted,
            files_reviewed=review.files_reviewed,
            findings_by_severity=findings_by_severity,
        )
