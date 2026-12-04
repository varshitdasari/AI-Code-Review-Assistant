from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


Severity = Literal["critical", "high", "medium", "low", "info"]
Category = Literal["security", "quality"]


class LLMReviewFinding(BaseModel):
    """Strict shape returned by the security and quality LLM passes."""

    model_config = ConfigDict(extra="forbid")

    finding_id: str = Field(min_length=1, max_length=160)
    category: Category
    rule_id: str = Field(min_length=2, max_length=80)
    title: str = Field(min_length=4, max_length=180)
    severity: Severity
    confidence: float = Field(ge=0.0, le=1.0)
    file_path: str = Field(min_length=1, max_length=1024)
    line_number: int = Field(ge=1)
    evidence: str = Field(min_length=1, max_length=1200)
    description: str = Field(min_length=10, max_length=3000)
    suggested_fix: str | None


class ReviewFinding(LLMReviewFinding):
    """Internal finding annotated with the pass that generated it."""

    origin: Literal["static", "security_llm", "quality_llm"] = "static"


class ReviewPassOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    findings: list[LLMReviewFinding]


class CriticDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding_id: str = Field(min_length=1, max_length=160)
    keep: bool
    reason: str = Field(min_length=3, max_length=1200)


class CriticPassOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decisions: list[CriticDecision]


class PRFileSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_path: str = Field(min_length=1, max_length=500)
    what_it_does: str = Field(min_length=5, max_length=1000)
    where_it_helps: str = Field(min_length=5, max_length=1000)


class PRSummaryOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose_summary: str = Field(min_length=10, max_length=2000)
    file_impacts: list[PRFileSummary] = Field(default_factory=list, max_length=30)
    security_and_quality_verdict: str = Field(min_length=5, max_length=1500)
