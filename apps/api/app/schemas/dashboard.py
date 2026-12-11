"""Typed dashboard API response schemas (Phase 5 Stages 3-4)."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class DashboardSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="ignore")


class SeverityCount(DashboardSchema):
    severity: str
    count: int


class CategoryCount(DashboardSchema):
    category: str
    count: int


class ActivityPoint(DashboardSchema):
    date: str
    reviews: int


class ReviewListItem(DashboardSchema):
    id: int
    repository: str
    pr_number: int
    pr_title: str | None = None
    author: str | None = None
    head_sha: str
    trigger_source: str
    status: str
    started_at: str | None = None
    finished_at: str | None = None
    files_reviewed: int
    comments_posted: int
    findings_count: int = 0


class ReviewListResponse(DashboardSchema):
    items: list[ReviewListItem]
    count: int
    limit: int
    offset: int


class ReviewFindingResponse(DashboardSchema):
    id: int
    category: str
    rule_id: str
    title: str
    severity: str
    confidence: float
    file_path: str
    line_number: int
    evidence: str | None = None
    description: str | None = None
    comment_published: bool
    github_comment_url: str | None = None
    created_at: str | None = None


class ReviewDetailResponse(ReviewListItem):
    base_ref: str | None = None
    head_ref: str | None = None
    summary: str | None = None
    findings: list[ReviewFindingResponse]


class DashboardMetrics(DashboardSchema):
    total_reviews: int
    successful_reviews: int
    failed_reviews: int
    repositories: int
    indexed_files: int
    total_findings: int
    critical_findings: int
    high_findings: int


class DashboardOverview(DashboardSchema):
    generated_at: str
    metrics: DashboardMetrics
    findings_by_severity: list[SeverityCount]
    findings_by_category: list[CategoryCount]
    activity_over_time: list[ActivityPoint]
    recent_activity: list[ReviewListItem]


class HotspotItem(DashboardSchema):
    repository: str
    file_path: str
    findings_count: int
    weighted_score: int
    critical_count: int
    high_count: int
    medium_count: int
    low_count: int
    security_count: int
    quality_count: int
    latest_finding_at: str | None = None


class HotspotsResponse(DashboardSchema):
    available: bool
    items: list[HotspotItem]
    count: int
    limit: int
    offset: int
    message: str = ""


class RepositoryDashboardItem(DashboardSchema):
    id: int
    full_name: str
    default_branch: str | None = None
    last_indexed_sha: str | None = None
    indexed_file_count: int
    chunk_count: int
    symbol_count: int
    import_count: int
    reference_count: int
    created_at: str | None = None
    updated_at: str | None = None


class RepositoryListResponse(DashboardSchema):
    items: list[RepositoryDashboardItem]
    count: int


class EvaluationModelResponse(DashboardSchema):
    model_id: str | None = None
    display_name: str | None = None
    provider: str | None = None
    model: str | None = None
    variant: str | None = None
    case_count: int | None = None
    tp: int | None = None
    fp: int | None = None
    fn: int | None = None
    precision: float | None = None
    recall: float | None = None
    f1: float | None = None
    f1_ci_95_low: float | None = None
    f1_ci_95_high: float | None = None
    file_localization_accuracy: float | None = None
    line_localization_accuracy: float | None = None
    judge_mean_explanation_quality: float | None = None
    case_failure_rate: float | None = None
    failed_or_partial_cases: int | None = None
    expected_findings: int | None = None
    predicted_findings: int | None = None
    clean_case_accuracy: float | None = None
    is_valid: bool


class EvaluationAblationResponse(DashboardSchema):
    model_id: str | None = None
    display_name: str | None = None
    variant: str | None = None
    critic_enabled: bool | None = None
    rag_enabled: bool | None = None
    tp: int | None = None
    fp: int | None = None
    fn: int | None = None
    precision: float | None = None
    recall: float | None = None
    f1: float | None = None
    case_failure_rate: float | None = None
    failed_or_partial_cases: int | None = None
    expected_findings: int | None = None
    predicted_findings: int | None = None
    clean_case_accuracy: float | None = None
    is_valid: bool | None = None


class EvaluationRunResponse(DashboardSchema):
    run_id: str
    split: str | None = None
    created_at: str | None = None
    models: list[EvaluationModelResponse]
    ablations: list[EvaluationAblationResponse]
    case_failure_rate: float | None = None
    failed_or_partial_cases: int | None = None
    expected_findings: int | None = None
    predicted_findings: int | None = None
    clean_case_accuracy: float | None = None
    is_valid: bool
    judge_mean_explanation_quality: float | None = None
    judge_error_count: int = 0
    source_file: str | None = None


class EvaluationListResponse(DashboardSchema):
    available: bool
    items: list[EvaluationRunResponse]
    count: int
    limit: int
    offset: int
    message: str | None = None
