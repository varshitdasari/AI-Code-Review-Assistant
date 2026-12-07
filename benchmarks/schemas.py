"""Typed data contracts for the Phase 4 benchmark system."""
from __future__ import annotations

import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator


Category = Literal["security", "quality"]
Provider = Literal["openai_compatible", "anthropic"]


class ExpectedFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Category
    rule_id: str = Field(min_length=2, max_length=100)
    file_path: str = Field(min_length=1, max_length=1024)
    line_number: int = Field(ge=1)
    severity: Literal["critical", "high", "medium", "low", "info"] = "medium"
    title: str = Field(min_length=4, max_length=180)


class RagContextItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1, max_length=1024)
    start_line: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    relationship: str | None = Field(default=None, max_length=80)
    content: str = Field(min_length=1, max_length=12000)

    @model_validator(mode="after")
    def validate_line_range(self) -> "RagContextItem":
        if self.start_line is not None and self.end_line is not None and self.end_line < self.start_line:
            raise ValueError("RAG context end_line must be greater than or equal to start_line")
        return self


class DatasetCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_version: str = Field(min_length=1, max_length=40)
    case_id: str = Field(min_length=3, max_length=80)
    split: Literal["dev", "holdout"]
    case_type: Literal["security", "quality", "clean"]
    language: str = Field(min_length=1, max_length=40)
    file_path: str = Field(min_length=1, max_length=1024)
    source_code: str = Field(min_length=1, max_length=50000)
    changed_lines: list[int] = Field(min_length=1)
    expected_findings: list[ExpectedFinding] = Field(default_factory=list)
    rag_context: list[RagContextItem] = Field(default_factory=list)
    notes: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def validate_ground_truth_locations(self) -> "DatasetCase":
        line_count = len(self.source_code.splitlines())
        changed = set(self.changed_lines)
        if len(changed) != len(self.changed_lines):
            raise ValueError(f"{self.case_id}: changed_lines contains duplicates")
        if any(line < 1 or line > line_count for line in changed):
            raise ValueError(f"{self.case_id}: changed_lines contains an invalid line")
        for finding in self.expected_findings:
            if finding.file_path != self.file_path:
                raise ValueError(
                    f"{self.case_id}: expected finding file_path must match case file_path"
                )
            if finding.line_number > line_count:
                raise ValueError(f"{self.case_id}: expected finding line is outside source")
            if finding.line_number not in changed:
                raise ValueError(f"{self.case_id}: expected finding must be on a changed line")
        if self.case_type == "clean" and self.expected_findings:
            raise ValueError(f"{self.case_id}: clean case cannot contain expected findings")
        if self.case_type != "clean" and not self.expected_findings:
            raise ValueError(f"{self.case_id}: positive case needs expected findings")
        if self.case_type in {"security", "quality"} and any(
            finding.category != self.case_type for finding in self.expected_findings
        ):
            raise ValueError(f"{self.case_id}: case_type must match expected finding category")
        return self


class ModelProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=2, max_length=100)
    display_name: str = Field(min_length=2, max_length=120)
    provider: Provider
    base_url: str = Field(min_length=8, max_length=500)
    model: str = Field(min_length=1, max_length=160)
    api_key_env: str | None = Field(default=None, max_length=100)
    enabled: bool = True
    timeout_seconds: float = Field(default=90.0, gt=0, le=600)
    max_output_tokens: int = Field(default=5000, ge=256, le=32000)
    json_mode: bool = True
    max_tokens_parameter: Literal["max_tokens", "max_completion_tokens"] = "max_completion_tokens"
    send_temperature_parameter: bool = True
    input_cost_per_1m_tokens_usd: float | None = Field(default=None, ge=0)
    output_cost_per_1m_tokens_usd: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_endpoint(self) -> "ModelProfile":
        parsed = urlsplit(self.base_url)
        if parsed.scheme not in {"https", "http"} or not parsed.netloc:
            raise ValueError("base_url must be an absolute HTTP(S) URL")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("base_url must not embed credentials, query parameters, or fragments")
        if self.api_key_env and not re.fullmatch(r"[A-Z_][A-Z0-9_]*", self.api_key_env):
            raise ValueError("api_key_env must be an environment variable name, not a secret value")
        if self.provider == "anthropic" and not self.api_key_env:
            raise ValueError("Anthropic profiles must set api_key_env")
        return self


class EvaluationDefaults(BaseModel):
    model_config = ConfigDict(extra="forbid")

    temperature: Literal[0, 0.0] = 0.0
    line_tolerance: int = Field(default=2, ge=0, le=20)
    min_confidence: float = Field(default=0.65, ge=0, le=1)
    require_same_rule_id: bool = True
    prompt_version: str = "phase4-review-v2"
    critic_prompt_version: str = "phase4-critic-v1"
    judge_prompt_version: str = "phase4-judge-v1"


class ModelConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    config_version: str = Field(min_length=1, max_length=40)
    defaults: EvaluationDefaults = Field(default_factory=EvaluationDefaults)
    models: list[ModelProfile] = Field(min_length=1)
    judge: ModelProfile | None = None

    @model_validator(mode="after")
    def validate_profiles(self) -> "ModelConfiguration":
        ids = [item.id for item in self.models]
        if len(ids) != len(set(ids)):
            raise ValueError("Model profile ids must be unique")
        if self.judge and self.judge.enabled:
            for candidate in self.models:
                if not candidate.enabled:
                    continue
                same_model = (
                    candidate.provider == self.judge.provider
                    and candidate.model.casefold() == self.judge.model.casefold()
                )
                if same_model:
                    raise ValueError(
                        f"Judge model must differ from tested model {candidate.id}; "
                        "choose an independent model/version"
                    )
        return self
