from __future__ import annotations

from pydantic import BaseModel, Field, field_validator
import re


class CIReviewRequest(BaseModel):
    repository: str = Field(min_length=3, max_length=255)
    pull_number: int = Field(gt=0, le=2_147_483_647)
    head_sha: str = Field(min_length=40, max_length=40)

    @field_validator("repository")
    @classmethod
    def validate_repository(cls, value: str) -> str:
        value = value.strip()
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", value)
        if not match or match.group(1) in {".", ".."} or match.group(2) in {".", ".."}:
            raise ValueError("repository must be in owner/name format")
        return value

    @field_validator("head_sha")
    @classmethod
    def normalize_head_sha(cls, value: str) -> str:
        if not re.fullmatch(r"[0-9a-fA-F]{40}", value):
            raise ValueError("head_sha must be a 40-character Git commit SHA")
        return value.lower()


class CIReviewAccepted(BaseModel):
    review_id: int
    status: str
    repository: str
    pull_number: int
    head_sha: str
    duplicate: bool = False
    message: str


class CIReviewStatus(BaseModel):
    review_id: int
    repository: str
    pull_number: int
    head_sha: str
    trigger_source: str
    status: str
    started_at: str | None
    finished_at: str | None
    comments_posted: int
    files_reviewed: int
    findings_by_severity: dict[str, int]
