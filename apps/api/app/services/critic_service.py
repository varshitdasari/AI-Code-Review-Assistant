"""Deterministic evidence gate plus optional independent LLM critic."""
from __future__ import annotations

import logging
import re
from collections.abc import Iterable

from app.config import settings
from app.schemas.review import ReviewFinding
from app.services.review_llm_client import run_critic_pass
from app.services.static_prefilter import ReviewFileContext, redact_line

logger = logging.getLogger(__name__)


def _normalize_evidence(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def has_valid_added_line_evidence(
    finding: ReviewFinding, file_contexts: dict[str, ReviewFileContext]
) -> tuple[bool, str]:
    context = file_contexts.get(finding.file_path)
    if context is None:
        return False, "The referenced file is not part of this review."
    if finding.line_number not in context.added_line_numbers:
        return False, "The cited line is not an added line in this pull request."
    lines = context.lines
    if finding.line_number < 1 or finding.line_number > len(lines):
        return False, "The cited line number is outside the current source file."

    actual = _normalize_evidence(redact_line(lines[finding.line_number - 1]))
    cited = _normalize_evidence(finding.evidence)
    if not actual or not cited:
        return False, "The finding has no usable source evidence."
    # The full line is preferred. A shorter exact substring is allowed for
    # long lines, but it must be at least 12 characters to avoid weak matches.
    if cited != actual and (len(cited) < 12 or cited not in actual):
        return False, "The quoted evidence does not match the source line."
    return True, "Evidence matches an added source line."


def _deduplicate(findings: Iterable[ReviewFinding]) -> list[ReviewFinding]:
    selected: dict[tuple[str, int, str], ReviewFinding] = {}
    for finding in findings:
        key = (finding.file_path, finding.line_number, finding.rule_id)
        previous = selected.get(key)
        if previous is None:
            selected[key] = finding
            continue
        if finding.confidence > previous.confidence:
            winner = finding
        else:
            winner = previous
            if previous.suggested_fix is None and finding.suggested_fix:
                winner = previous.model_copy(update={"suggested_fix": finding.suggested_fix})
        # Preserve the deterministic origin when a model finding describes the
        # same rule and line. This keeps the static fallback available if the
        # remote critic is unavailable.
        if previous.origin == "static" or finding.origin == "static":
            winner = winner.model_copy(update={"origin": "static"})
        selected[key] = winner
    return list(selected.values())


def filter_false_positives(
    findings: Iterable[ReviewFinding],
    file_contexts: dict[str, ReviewFileContext],
    *,
    use_llm_critic: bool,
) -> list[ReviewFinding]:
    """Reject findings that cannot be grounded in changed source code."""
    evidence_valid: list[ReviewFinding] = []
    for finding in findings:
        if finding.confidence < settings.review_min_confidence:
            continue
        is_valid, reason = has_valid_added_line_evidence(finding, file_contexts)
        if not is_valid:
            logger.info("Critic rejected %s: %s", finding.finding_id, reason)
            continue
        evidence_valid.append(finding)

    candidates = _deduplicate(evidence_valid)
    if not candidates or not use_llm_critic or settings.review_llm_provider != "openai":
        return candidates

    payload = []
    for item in candidates:
        context = file_contexts[item.file_path]
        source_lines = context.lines
        start = max(1, item.line_number - 5)
        end = min(len(source_lines), item.line_number + 5)
        surrounding = [
            f"{number}: {redact_line(source_lines[number - 1])}"
            for number in range(start, end + 1)
        ]
        payload.append({
            **item.model_dump(exclude={"origin"}),
            "source_context": "\n".join(surrounding),
        })
    try:
        critic_output = run_critic_pass(payload)
    except Exception:
        # Keep deterministic static findings if the remote critic is unavailable;
        # discard model-only findings rather than publishing uncriticized claims.
        logger.exception("False-positive LLM critic failed; using static-only fallback")
        return [item for item in candidates if item.origin == "static"]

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
        else:
            logger.info("LLM critic rejected %s: %s", finding.finding_id, decision.reason)
    return accepted
