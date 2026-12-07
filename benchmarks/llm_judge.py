"""Independent LLM-as-a-Judge for explanation quality only."""
from __future__ import annotations

from typing import Any

from benchmarks.model_clients import invoke_json_model
from benchmarks.prompts import judge_system_prompt
from benchmarks.schemas import DatasetCase, ModelProfile
from app.services.static_prefilter import redact_line, redact_source

_SCORE_FIELDS = (
    "clarity",
    "evidence_reference_quality",
    "actionability",
    "conciseness",
    "explanation_quality",
)


def judge_case(
    case: DatasetCase,
    findings: list[dict[str, Any]],
    judge_model: ModelProfile,
) -> dict[str, Any]:
    if not findings:
        return {"case_id": case.case_id, "scores": [], "mean_explanation_quality": None}

    result = invoke_json_model(
        judge_model,
        system_prompt=judge_system_prompt(),
        user_payload={
            "case_id": case.case_id,
            "file_path": case.file_path,
            "source_code": redact_source(case.source_code),
            "review_findings": [
                {
                    "finding_id": item.get("finding_id"),
                    "title": redact_line(str(item.get("title") or "")),
                    "evidence": redact_line(str(item.get("evidence") or "")),
                    "description": redact_source(str(item.get("description") or "")),
                    "suggested_fix": (
                        redact_source(str(item.get("suggested_fix")))
                        if item.get("suggested_fix") is not None else None
                    ),
                }
                for item in findings
            ],
        },
        temperature=0,
    )
    raw_scores = result.data.get("scores")
    if not isinstance(raw_scores, list):
        raise ValueError("Judge response must contain a scores array")

    expected_ids = {str(item.get("finding_id")) for item in findings}
    validated: list[dict[str, Any]] = []
    seen: set[str] = set()
    for score in raw_scores:
        if not isinstance(score, dict):
            continue
        finding_id = str(score.get("finding_id", ""))
        if finding_id not in expected_ids or finding_id in seen:
            continue
        item: dict[str, Any] = {"case_id": case.case_id, "finding_id": finding_id}
        for field in _SCORE_FIELDS:
            value = score.get(field)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 1 <= value <= 5:
                raise ValueError(f"Judge field {field} must be a score from 1 to 5")
            item[field] = round(float(value), 2)
        item["rationale"] = str(score.get("rationale", ""))[:1000]
        validated.append(item)
        seen.add(finding_id)
    missing = expected_ids - seen
    if missing:
        raise ValueError(f"Judge omitted finding ids: {', '.join(sorted(missing))}")

    mean_score = sum(item["explanation_quality"] for item in validated) / len(validated)
    return {
        "case_id": case.case_id,
        "scores": validated,
        "mean_explanation_quality": round(mean_score, 4),
        "raw_text": result.raw_text,
        "latency_ms": result.latency_ms,
        "usage": result.usage,
        "response_fingerprint": result.response_fingerprint,
    }
