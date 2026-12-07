"""Side-effect-free benchmark adapter over the Phase 3 review primitives.

This module reuses the production static pre-filter, Pydantic finding schema,
and deterministic evidence validator. It deliberately never imports or calls
GitHub comment-publication functions.
"""
from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from app.schemas.review import CriticPassOutput, ReviewFinding, ReviewPassOutput
from app.services.critic_service import has_valid_added_line_evidence
from app.services.static_prefilter import (
    ReviewFileContext,
    redact_line,
    redact_source,
    run_static_prefilter,
)

from benchmarks.model_clients import invoke_json_model
from benchmarks.prompts import critic_system_prompt, review_system_prompt
from benchmarks.schemas import DatasetCase, ModelProfile


def _stable_finding_id(path: str, line: int, rule_id: str, evidence: str) -> str:
    raw = f"{path}|{line}|{rule_id}|{evidence}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def _as_dicts(findings: list[ReviewFinding]) -> list[dict[str, Any]]:
    return [item.model_dump(exclude={"origin"}) for item in findings]


def _deduplicate(findings: list[ReviewFinding]) -> list[ReviewFinding]:
    chosen: dict[tuple[str, int, str], ReviewFinding] = {}
    for finding in findings:
        key = (finding.file_path, finding.line_number, finding.rule_id.upper())
        previous = chosen.get(key)
        if previous is None or finding.confidence > previous.confidence:
            chosen[key] = finding
        elif previous.suggested_fix is None and finding.suggested_fix:
            chosen[key] = previous.model_copy(update={"suggested_fix": finding.suggested_fix})
    return list(chosen.values())


def _parse_review_output(raw: dict[str, Any], pass_name: str) -> list[ReviewFinding]:
    parsed = ReviewPassOutput.model_validate(raw)
    expected_category = "security" if pass_name == "security" else "quality"
    output: list[ReviewFinding] = []
    for candidate in parsed.findings:
        if candidate.category != expected_category:
            continue
        output.append(
            ReviewFinding(**candidate.model_dump(), origin=f"{pass_name}_llm")
        )
    return output


def _candidate_payload(
    findings: list[ReviewFinding], context: ReviewFileContext
) -> list[dict[str, Any]]:
    lines = context.lines
    payload: list[dict[str, Any]] = []
    for finding in findings:
        start = max(1, finding.line_number - 5)
        end = min(len(lines), finding.line_number + 5)
        snippet = "\n".join(
            f"{number}: {redact_line(lines[number - 1])}"
            for number in range(start, end + 1)
        )
        payload.append({
            **finding.model_dump(exclude={"origin"}),
            "source_context": snippet,
        })
    return payload


def _run_model_critic(
    model: ModelProfile,
    candidates: list[ReviewFinding],
    context: ReviewFileContext,
) -> tuple[list[ReviewFinding], dict[str, Any]]:
    request = {"candidate_findings": _candidate_payload(candidates, context)}
    result = invoke_json_model(
        model,
        system_prompt=critic_system_prompt(),
        user_payload=request,
        temperature=0,
    )
    critic_output = CriticPassOutput.model_validate(result.data)
    decisions = {item.finding_id: item for item in critic_output.decisions}
    accepted: list[ReviewFinding] = []
    for finding in candidates:
        decision = decisions.get(finding.finding_id)
        if decision is None:
            if finding.origin == "static":
                accepted.append(finding)
            continue
        if decision.keep:
            accepted.append(finding)
    return accepted, {
        "stage": "critic",
        "raw_text": result.raw_text,
        "latency_ms": result.latency_ms,
        "usage": result.usage,
        "response_fingerprint": result.response_fingerprint,
    }


def run_review_case(
    case: DatasetCase,
    model: ModelProfile,
    *,
    critic_enabled: bool,
    rag_enabled: bool,
    min_confidence: float = 0.65,
) -> dict[str, Any]:
    """Run static + security + quality + evidence gate + optional critic.

    A failure in either review pass mirrors the production static fallback:
    discard the partial LLM result and retain deterministic static candidates.
    """
    started = time.perf_counter()
    context = ReviewFileContext(
        path=case.file_path,
        language=case.language,
        source=case.source_code,
        added_line_numbers=frozenset(case.changed_lines),
    )
    static_findings = run_static_prefilter(
        case.file_path, case.source_code, case.changed_lines
    )
    rag_context = (
        [{**item.model_dump(), "content": redact_source(item.content)} for item in case.rag_context]
        if rag_enabled else []
    )
    input_payload = {
        "case_id": case.case_id,
        "review_scope": "Only report issues on changed_lines in the supplied file.",
        "file": {
            "path": case.file_path,
            "language": case.language,
            "changed_lines": case.changed_lines,
            "source_code": redact_source(case.source_code),
        },
        "static_candidates": _as_dicts(static_findings),
        "related_repository_context": rag_context,
    }

    raw_outputs: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    llm_findings: list[ReviewFinding] = []
    llm_calls: list[dict[str, Any]] = []

    for pass_name in ("security", "quality"):
        try:
            result = invoke_json_model(
                model,
                system_prompt=review_system_prompt(pass_name),
                user_payload=input_payload,
                temperature=0,
            )
            parsed_findings = _parse_review_output(result.data, pass_name)
            llm_findings.extend(parsed_findings)
            llm_calls.append({
                "stage": pass_name,
                "raw_text": result.raw_text,
                "latency_ms": result.latency_ms,
                "usage": result.usage,
                "response_fingerprint": result.response_fingerprint,
            })
        except Exception as exc:
            errors.append({"stage": pass_name, "error": str(exc)})
            # Match the production orchestration's all-or-static fallback.
            llm_findings = []
            break

    candidates = static_findings if errors else [*static_findings, *llm_findings]
    grounded: list[ReviewFinding] = []
    for finding in candidates:
        if finding.confidence < min_confidence:
            continue
        valid, _reason = has_valid_added_line_evidence(finding, {case.file_path: context})
        if valid:
            grounded.append(finding)
    grounded = _deduplicate(grounded)

    accepted = grounded
    if critic_enabled and grounded:
        try:
            accepted, critic_call = _run_model_critic(model, grounded, context)
            llm_calls.append(critic_call)
        except Exception as exc:
            errors.append({"stage": "critic", "error": str(exc)})
            # Same conservative fallback as Phase 3: keep deterministic findings only.
            accepted = [item for item in grounded if item.origin == "static"]

    raw_outputs.extend(llm_calls)
    predicted = []
    for item in accepted:
        value = item.model_dump()
        # Keep the model-provided finding id if present; ensure deterministic fallback id.
        if not value.get("finding_id"):
            value["finding_id"] = _stable_finding_id(
                item.file_path, item.line_number, item.rule_id, item.evidence
            )
        predicted.append(value)

    latency_total = sum(int(item.get("latency_ms", 0)) for item in llm_calls)
    input_tokens = sum(int(item.get("usage", {}).get("input_tokens", 0)) for item in llm_calls)
    output_tokens = sum(int(item.get("usage", {}).get("output_tokens", 0)) for item in llm_calls)
    return {
        "case_id": case.case_id,
        "predicted_findings": predicted,
        "static_findings": _as_dicts(static_findings),
        "raw_outputs": raw_outputs,
        "errors": errors,
        "status": "failed" if errors and not predicted else ("partial" if errors else "completed"),
        "latency_ms": latency_total,
        "wall_time_ms": int((time.perf_counter() - started) * 1000),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "critic_enabled": critic_enabled,
        "rag_enabled": rag_enabled,
        "rag_context_items": len(rag_context),
    }
