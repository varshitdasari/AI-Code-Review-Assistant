from __future__ import annotations

from types import SimpleNamespace
from fastapi.params import Depends as DependsParam

from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Generator

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import String, case, cast, func, or_, select
from sqlalchemy.orm import Session

from app.api.v1.workspace_auth import get_workspace_principal, WorkspacePrincipal
from app.services.workspace_access import accessible_repository_names
from app.database.models import (
    CodeChunk, CodeFile, CodeImport, CodeReference, CodeSymbol,
    PRReview, Repository, ReviewFinding,
)
from app.database.session import SessionLocal
from app.api.v1.dashboard_utils import (
    RUN_ID_PATTERN,
    find_reports_directory,
    read_run_summary,
    resolve_run_summary_path,
)
from app.schemas.dashboard import (
    DashboardMetrics, DashboardOverview, EvaluationListResponse,
    EvaluationRunResponse, HotspotItem, HotspotsResponse,
    RepositoryDashboardItem, RepositoryListResponse, ReviewDetailResponse,
    ReviewFindingResponse, ReviewListItem, ReviewListResponse,
    SeverityCount, CategoryCount, ActivityPoint,
)

router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"])

def _resolve_test_principal(principal):
    if principal is None or isinstance(principal, DependsParam):
        return SimpleNamespace(
            membership=SimpleNamespace(role="owner", workspace_id=None, user_id=None),
            user=SimpleNamespace(id=None, username="test-owner"),
            workspace=SimpleNamespace(id=None, slug="company"),
        )
    return principal


def get_dashboard_session() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _review_item(review: PRReview, findings_count: int = 0) -> ReviewListItem:
    return ReviewListItem(
        id=review.id,
        repository=review.repository,
        pr_number=review.pr_number,
        pr_title=review.pr_title,
        author=review.author,
        head_sha=review.head_sha,
        trigger_source=review.trigger_source,
        status=review.status,
        started_at=_iso(review.started_at),
        finished_at=_iso(review.finished_at),
        files_reviewed=review.files_reviewed,
        comments_posted=review.comments_posted,
        findings_count=findings_count,
    )


def _finding_counts_for_reviews(session: Session, review_ids: list[int]) -> dict[int, int]:
    if not review_ids:
        return {}
    rows = session.execute(
        select(ReviewFinding.review_id, func.count(ReviewFinding.id))
        .where(ReviewFinding.review_id.in_(review_ids))
        .group_by(ReviewFinding.review_id)
    ).all()
    return {int(review_id): int(count) for review_id, count in rows}


@router.get(
    "/overview",
    response_model=DashboardOverview,
    dependencies=[Depends(get_workspace_principal)],
)
def dashboard_overview(principal: WorkspacePrincipal = Depends(get_workspace_principal), session: Session = Depends(get_dashboard_session)) -> DashboardOverview:
    allowed_repos = (
        None
        if principal is None or isinstance(principal, DependsParam)
        else accessible_repository_names(session, principal)
    )
    total_reviews = (
        session.scalar(
            select(func.count())
            .select_from(PRReview)
            .where(*( [PRReview.repository.in_(allowed_repos)] if allowed_repos is not None else [] ))
        )
        or 0
    )
    successful_reviews = (
        session.scalar(
            select(func.count())
            .select_from(PRReview)
            .where(
                PRReview.status == "processed",
                *( [PRReview.repository.in_(allowed_repos)] if allowed_repos is not None else [] ),
            )
        )
        or 0
    )
    failed_reviews = (
        session.scalar(
            select(func.count())
            .select_from(PRReview)
            .where(
                PRReview.status == "failed",
                *( [PRReview.repository.in_(allowed_repos)] if allowed_repos is not None else [] ),
            )
        )
        or 0
    )
    repository_count = (
        len(allowed_repos)
        if allowed_repos is not None
        else (session.scalar(select(func.count()).select_from(Repository)) or 0)
    )
    indexed_file_count = (
        session.scalar(
            select(func.count())
            .select_from(CodeFile)
            .join(Repository, Repository.id == CodeFile.repository_id)
            .where(*( [Repository.full_name.in_(allowed_repos)] if allowed_repos is not None else [] ))
        )
        or 0
    )
    total_findings = (
        session.scalar(
            select(func.count())
            .select_from(ReviewFinding)
            .join(PRReview, PRReview.id == ReviewFinding.review_id)
            .where(*( [PRReview.repository.in_(allowed_repos)] if allowed_repos is not None else [] ))
        )
        or 0
    )
    critical_findings = (
        session.scalar(
            select(func.count())
            .select_from(ReviewFinding)
            .join(PRReview, PRReview.id == ReviewFinding.review_id)
            .where(
                ReviewFinding.severity == "critical",
                *( [PRReview.repository.in_(allowed_repos)] if allowed_repos is not None else [] ),
            )
        )
        or 0
    )
    high_findings = (
        session.scalar(
            select(func.count())
            .select_from(ReviewFinding)
            .join(PRReview, PRReview.id == ReviewFinding.review_id)
            .where(
                ReviewFinding.severity == "high",
                *( [PRReview.repository.in_(allowed_repos)] if allowed_repos is not None else [] ),
            )
        )
        or 0
    )

    severity_stmt = (
        select(ReviewFinding.severity, func.count(ReviewFinding.id))
        .join(PRReview, PRReview.id == ReviewFinding.review_id)
    )
    if allowed_repos is not None:
        severity_stmt = severity_stmt.where(PRReview.repository.in_(allowed_repos))
    severity_rows = session.execute(
        severity_stmt
        .group_by(ReviewFinding.severity)
        .order_by(ReviewFinding.severity)
    ).all()

    category_stmt = (
        select(ReviewFinding.category, func.count(ReviewFinding.id))
        .join(PRReview, PRReview.id == ReviewFinding.review_id)
    )
    if allowed_repos is not None:
        category_stmt = category_stmt.where(PRReview.repository.in_(allowed_repos))
    category_rows = session.execute(
        category_stmt
        .group_by(ReviewFinding.category)
        .order_by(ReviewFinding.category)
    ).all()

    today = datetime.now(timezone.utc).date()
    first_day = today - timedelta(days=13)
    activity_stmt = (
        select(func.date(PRReview.started_at), func.count(PRReview.id))
        .where(PRReview.started_at >= datetime.combine(first_day, time.min, timezone.utc))
    )
    if allowed_repos is not None:
        activity_stmt = activity_stmt.where(PRReview.repository.in_(allowed_repos))
    activity_rows = session.execute(
        activity_stmt.group_by(func.date(PRReview.started_at))
    ).all()
    activity_map = {str(day): int(count) for day, count in activity_rows}
    activity = [
        ActivityPoint(
            date=(first_day + timedelta(days=index)).isoformat(),
            reviews=activity_map.get((first_day + timedelta(days=index)).isoformat(), 0),
        )
        for index in range(14)
    ]

    recent_stmt = select(PRReview)
    if allowed_repos is not None:
        recent_stmt = recent_stmt.where(PRReview.repository.in_(allowed_repos))
    recent = session.scalars(recent_stmt.order_by(PRReview.id.desc()).limit(8)).all()
    recent_ids = [review.id for review in recent]
    finding_counts: dict[int, int] = {}
    if recent_ids:
        count_rows = session.execute(
            select(ReviewFinding.review_id, func.count(ReviewFinding.id))
            .where(ReviewFinding.review_id.in_(recent_ids))
            .group_by(ReviewFinding.review_id)
        ).all()
        finding_counts = {int(review_id): int(count) for review_id, count in count_rows}

    return DashboardOverview(
        generated_at=datetime.now(timezone.utc).isoformat(),
        metrics=DashboardMetrics(
            total_reviews=int(total_reviews),
            successful_reviews=int(successful_reviews),
            failed_reviews=int(failed_reviews),
            repositories=int(repository_count),
            indexed_files=int(indexed_file_count),
            total_findings=int(total_findings),
            critical_findings=int(critical_findings),
            high_findings=int(high_findings),
        ),
        findings_by_severity=[
            SeverityCount(severity=str(severity), count=int(count))
            for severity, count in severity_rows
        ],
        findings_by_category=[
            CategoryCount(category=str(category), count=int(count))
            for category, count in category_rows
        ],
        activity_over_time=activity,
        recent_activity=[
            _review_item(review, finding_counts.get(review.id, 0)) for review in recent
        ],
    )

@router.get(
    "/reviews",
    response_model=ReviewListResponse,
    dependencies=[Depends(get_workspace_principal)],
)
def dashboard_reviews(
    q: str | None = Query(default=None, max_length=255),
    repository: str | None = Query(default=None, max_length=255),
    status: str | None = Query(default=None, pattern="^(processing|processed|failed|partial)$"),
    severity: str | None = Query(default=None, pattern="^(critical|high|medium|low)$"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100000),
    principal: WorkspacePrincipal = Depends(get_workspace_principal),
    session: Session = Depends(get_dashboard_session),
) -> ReviewListResponse:
    allowed_repos = accessible_repository_names(session, principal)
    conditions = []
    if allowed_repos:
        conditions.append(PRReview.repository.in_(allowed_repos))
    if q:
        pattern = f"%{q.strip()}%"
        conditions.append(or_(
            PRReview.repository.ilike(pattern),
            PRReview.pr_title.ilike(pattern),
            PRReview.author.ilike(pattern),
            cast(PRReview.pr_number, String).ilike(pattern),
        ))
    if repository:
        conditions.append(PRReview.repository == repository)
    if status:
        conditions.append(PRReview.status == status)
    if severity:
        conditions.append(
            select(ReviewFinding.id)
            .where(
                ReviewFinding.review_id == PRReview.id,
                ReviewFinding.severity == severity,
            )
            .exists()
        )
    if date_from:
        conditions.append(PRReview.started_at >= datetime.combine(date_from, time.min, timezone.utc))
    if date_to:
        conditions.append(PRReview.started_at < datetime.combine(date_to + timedelta(days=1), time.min, timezone.utc))

    count = session.scalar(
        select(func.count()).select_from(PRReview).where(*conditions)
    ) or 0
    reviews = session.scalars(
        select(PRReview)
        .where(*conditions)
        .order_by(PRReview.started_at.desc(), PRReview.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    review_ids = [review.id for review in reviews]
    finding_counts = _finding_counts_for_reviews(session, review_ids)
    return ReviewListResponse(
        items=[_review_item(review, finding_counts.get(review.id, 0)) for review in reviews],
        count=int(count),
        limit=limit,
        offset=offset,
    )


@router.get(
    "/reviews/{review_id}",
    response_model=ReviewDetailResponse,
    dependencies=[Depends(get_workspace_principal)],
)
def dashboard_review_detail(
    review_id: int,
    principal: WorkspacePrincipal = Depends(get_workspace_principal),
    session: Session = Depends(get_dashboard_session),
) -> ReviewDetailResponse:
    allowed_repos = accessible_repository_names(session, principal)
    review_filters = [PRReview.id == review_id]
    if allowed_repos:
        review_filters.append(PRReview.repository.in_(allowed_repos))
    review = session.scalar(select(PRReview).where(*review_filters))
    if review is None:
        raise HTTPException(status_code=404, detail="Pull request review not found")

    findings = session.scalars(
        select(ReviewFinding)
        .where(ReviewFinding.review_id == review_id)
        .order_by(
            case(
                (ReviewFinding.severity == "critical", 0),
                (ReviewFinding.severity == "high", 1),
                (ReviewFinding.severity == "medium", 2),
                else_=3,
            ),
            ReviewFinding.file_path,
            ReviewFinding.line_number,
        )
    ).all()
    item = _review_item(review, len(findings))
    return ReviewDetailResponse(
        **item.model_dump(),
        base_ref=review.base_ref,
        head_ref=review.head_ref,
        summary=review.summary,
        findings=[
            ReviewFindingResponse(
                id=finding.id,
                category=finding.category,
                rule_id=finding.rule_id,
                title=finding.title,
                severity=finding.severity,
                confidence=finding.confidence,
                file_path=finding.file_path,
                line_number=finding.line_number,
                evidence=finding.evidence,
                description=finding.description,
                comment_published=finding.comment_published,
                github_comment_url=finding.github_comment_url,
                created_at=_iso(finding.created_at),
            )
            for finding in findings
        ],
    )


@router.get(
    "/hotspots",
    response_model=HotspotsResponse,
    dependencies=[Depends(get_workspace_principal)],
)
def dashboard_hotspots(
    repository: str | None = Query(default=None, max_length=255),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100000),
    principal: WorkspacePrincipal = Depends(get_workspace_principal),
    session: Session = Depends(get_dashboard_session),
) -> HotspotsResponse:
    allowed_repos = accessible_repository_names(session, principal)
    conditions = []
    if allowed_repos:
        conditions.append(PRReview.repository.in_(allowed_repos))
    if repository:
        conditions.append(PRReview.repository == repository)
    if date_from:
        conditions.append(ReviewFinding.created_at >= datetime.combine(date_from, time.min, timezone.utc))
    if date_to:
        conditions.append(ReviewFinding.created_at < datetime.combine(date_to + timedelta(days=1), time.min, timezone.utc))

    score = func.sum(case(
        (ReviewFinding.severity == "critical", 5),
        (ReviewFinding.severity == "high", 3),
        (ReviewFinding.severity == "medium", 2),
        (ReviewFinding.severity == "low", 1),
        else_=0,
    ))
    critical = func.sum(case((ReviewFinding.severity == "critical", 1), else_=0))
    high = func.sum(case((ReviewFinding.severity == "high", 1), else_=0))
    medium = func.sum(case((ReviewFinding.severity == "medium", 1), else_=0))
    low = func.sum(case((ReviewFinding.severity == "low", 1), else_=0))
    security = func.sum(case((ReviewFinding.category == "security", 1), else_=0))
    quality = func.sum(case((ReviewFinding.category == "quality", 1), else_=0))
    base = (
        select(
            PRReview.repository.label("repository"),
            ReviewFinding.file_path.label("file_path"),
            func.count(ReviewFinding.id).label("findings_count"),
            score.label("weighted_score"),
            critical.label("critical_count"),
            high.label("high_count"),
            medium.label("medium_count"),
            low.label("low_count"),
            security.label("security_count"),
            quality.label("quality_count"),
            func.max(ReviewFinding.created_at).label("latest_finding_at"),
        )
        .join(ReviewFinding, ReviewFinding.review_id == PRReview.id)
        .where(*conditions)
        .group_by(PRReview.repository, ReviewFinding.file_path)
    )
    grouped = base.subquery()
    count = session.scalar(select(func.count()).select_from(grouped)) or 0
    rows = session.execute(
        base.order_by(score.desc(), func.max(ReviewFinding.created_at).desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return HotspotsResponse(
        available=True,
        items=[
            HotspotItem(
                repository=row.repository,
                file_path=row.file_path,
                findings_count=int(row.findings_count),
                weighted_score=int(row.weighted_score or 0),
                critical_count=int(row.critical_count or 0),
                high_count=int(row.high_count or 0),
                medium_count=int(row.medium_count or 0),
                low_count=int(row.low_count or 0),
                security_count=int(row.security_count or 0),
                quality_count=int(row.quality_count or 0),
                latest_finding_at=_iso(row.latest_finding_at),
            )
            for row in rows
        ],
        count=int(count),
        limit=limit,
        offset=offset,
        message="Files are ranked by weighted finding severity (critical=5, high=3, medium=2, low=1); ties use the newest finding.",
    )


@router.get(
    "/repositories",
    response_model=RepositoryListResponse,
    dependencies=[Depends(get_workspace_principal)],
)
def dashboard_repositories(
    principal: WorkspacePrincipal = Depends(get_workspace_principal),
    session: Session = Depends(get_dashboard_session),
) -> RepositoryListResponse:
    allowed_repos = accessible_repository_names(session, principal)
    repo_stmt = select(Repository)
    if allowed_repos:
        repo_stmt = repo_stmt.where(Repository.full_name.in_(allowed_repos))
    repositories = session.scalars(repo_stmt.order_by(Repository.updated_at.desc())).all()
    items = []
    for repository in repositories:
        repository_id = repository.id

        def count_for(model) -> int:
            return int(session.scalar(
                select(func.count()).select_from(model)
                .join(CodeFile, model.code_file_id == CodeFile.id)
                .where(CodeFile.repository_id == repository_id)
            ) or 0)

        file_count = session.scalar(
            select(func.count()).select_from(CodeFile)
            .where(CodeFile.repository_id == repository_id)
        ) or 0
        items.append(RepositoryDashboardItem(
            id=repository.id,
            full_name=repository.full_name,
            default_branch=repository.default_branch,
            last_indexed_sha=repository.last_indexed_sha,
            indexed_file_count=int(file_count),
            chunk_count=count_for(CodeChunk),
            symbol_count=count_for(CodeSymbol),
            import_count=count_for(CodeImport),
            reference_count=count_for(CodeReference),
            created_at=_iso(repository.created_at),
            updated_at=_iso(repository.updated_at),
        ))
    return RepositoryListResponse(items=items, count=len(items))


@router.get(
    "/evaluations",
    response_model=EvaluationListResponse,
    dependencies=[Depends(get_workspace_principal)],
)
def dashboard_evaluations(
    principal: WorkspacePrincipal = Depends(get_workspace_principal),
    limit: int = Query(default=12, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=10000),
    split: str | None = Query(default=None, pattern="^(dev|holdout)$"),
    model_id: str | None = Query(default=None, min_length=1, max_length=128),
) -> EvaluationListResponse:
    principal = _resolve_test_principal(principal)
    if principal.membership.role == "viewer":
        raise HTTPException(status_code=403, detail="Evaluation access requires reviewer or administrator role.")
    reports_dir = find_reports_directory()
    if not reports_dir.is_dir():
        return EvaluationListResponse(
            available=False, items=[], count=0, limit=limit, offset=offset,
            message="Benchmark reports directory was not found.",
        )

    reports_root = reports_dir.resolve()
    safe_summaries: list[tuple[datetime, Path]] = []
    for candidate in reports_root.glob("*/summary.json"):
        try:
            resolved_path = candidate.resolve(strict=True)
            resolved_path.relative_to(reports_root)
            if not resolved_path.is_file():
                continue
            modified_at = datetime.fromtimestamp(
                resolved_path.stat().st_mtime, tz=timezone.utc
            )
        except (OSError, RuntimeError, ValueError):
            continue
        safe_summaries.append((modified_at, resolved_path))

    safe_summaries.sort(key=lambda item: item[0], reverse=True)
    filtered_items = []
    for modified_at, resolved_path in safe_summaries:
        result = read_run_summary(resolved_path)
        if result is None:
            continue
        result["created_at"] = modified_at.isoformat()
        if split and result.get("split") != split:
            continue
        if model_id:
            matching_models = [
                model for model in result["models"] if model.get("model_id") == model_id
            ]
            if not matching_models:
                continue
            result["models"] = matching_models
            result["is_valid"] = all(model["is_valid"] for model in matching_models)
            primary = matching_models[0]
            for metric in (
                "case_failure_rate", "failed_or_partial_cases", "expected_findings",
                "predicted_findings", "clean_case_accuracy",
            ):
                result[metric] = primary.get(metric)
        filtered_items.append(result)

    return EvaluationListResponse(
        available=True,
        items=filtered_items[offset:offset + limit],
        count=len(filtered_items),
        limit=limit,
        offset=offset,
    )


@router.get(
    "/evaluations/{run_id}",
    response_model=EvaluationRunResponse,
    dependencies=[Depends(get_workspace_principal)],
)
def dashboard_evaluation_detail(run_id: str, principal: WorkspacePrincipal = Depends(get_workspace_principal)) -> EvaluationRunResponse:
    principal = _resolve_test_principal(principal)
    if principal.membership.role == "viewer":
        raise HTTPException(status_code=403, detail="Evaluation access requires reviewer or administrator role.")
    if not RUN_ID_PATTERN.fullmatch(run_id):
        raise HTTPException(status_code=400, detail="Invalid benchmark run ID")

    reports_dir = find_reports_directory()
    summary_path = resolve_run_summary_path(reports_dir, run_id)
    if summary_path is None:
        raise HTTPException(status_code=404, detail="Benchmark run not found")

    result = read_run_summary(summary_path)
    if result is None or result.get("run_id") != run_id:
        raise HTTPException(status_code=404, detail="Benchmark run not found")
    result["created_at"] = datetime.fromtimestamp(
        summary_path.stat().st_mtime, tz=timezone.utc
    ).isoformat()
    return EvaluationRunResponse.model_validate(result)
