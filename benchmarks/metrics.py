"""Precision, recall, F1, localization, and case-bootstrap uncertainty metrics."""
from __future__ import annotations

import random
from collections import defaultdict
from typing import Any, Iterable

from benchmarks.matching import match_findings

BOOTSTRAP_RESAMPLES = 1000
BOOTSTRAP_SEED = 42


def _prf(tp: int, fp: int, fn: int) -> dict[str, float | int]:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if precision + recall else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1": round(f1, 6),
    }


def _f1_from_counts(tp: int, fp: int, fn: int) -> float:
    denominator = (2 * tp) + fp + fn
    return (2 * tp / denominator) if denominator else 0.0


def _percentile(sorted_values: list[float], probability: float) -> float:
    """Linear-interpolated percentile matching the common (n-1)*p method."""
    if not sorted_values:
        return 0.0
    position = (len(sorted_values) - 1) * probability
    lower = int(position)
    upper = min(lower + 1, len(sorted_values) - 1)
    fraction = position - lower
    return sorted_values[lower] + (sorted_values[upper] - sorted_values[lower]) * fraction


def bootstrap_f1_confidence_interval(
    rows: Iterable[dict[str, Any]],
    *,
    line_tolerance: int = 2,
    require_same_rule_id: bool = True,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, float | int | None]:
    """Return a seeded percentile 95% CI by resampling benchmark cases.

    Each sampled unit is a complete case (including all expected/predicted
    findings for that case). This preserves multi-finding case structure and
    estimates uncertainty across cases rather than incorrectly resampling
    individual findings. The fixed default seed makes reports reproducible.
    """
    case_rows = list(rows)
    if not case_rows:
        return {
            "f1_ci_95_low": None,
            "f1_ci_95_high": None,
            "bootstrap_resamples": resamples,
            "bootstrap_seed": seed,
        }
    if resamples < 1:
        raise ValueError("resamples must be at least 1")

    case_counts: list[tuple[int, int, int]] = []
    for row in case_rows:
        matched = match_findings(
            row.get("expected_findings", []),
            row.get("predicted_findings", []),
            line_tolerance=line_tolerance,
            require_same_rule_id=require_same_rule_id,
        )
        case_counts.append((matched["tp"], matched["fp"], matched["fn"]))

    rng = random.Random(seed)
    case_count = len(case_counts)
    f1_values: list[float] = []
    for _ in range(resamples):
        tp = fp = fn = 0
        for index in (rng.randrange(case_count) for _ in range(case_count)):
            case_tp, case_fp, case_fn = case_counts[index]
            tp += case_tp
            fp += case_fp
            fn += case_fn
        f1_values.append(_f1_from_counts(tp, fp, fn))

    f1_values.sort()
    return {
        "f1_ci_95_low": round(_percentile(f1_values, 0.025), 6),
        "f1_ci_95_high": round(_percentile(f1_values, 0.975), 6),
        "bootstrap_resamples": resamples,
        "bootstrap_seed": seed,
    }


def score_case(
    expected: list[dict[str, Any]],
    predicted: list[dict[str, Any]],
    *,
    line_tolerance: int = 2,
    require_same_rule_id: bool = True,
) -> dict[str, Any]:
    matching = match_findings(
        expected,
        predicted,
        line_tolerance=line_tolerance,
        require_same_rule_id=require_same_rule_id,
    )
    semantic = matching["semantic_match_count"]
    file_matches = matching["file_match_count"]
    strict = matching["localization_match_count"]
    return {
        **_prf(matching["tp"], matching["fp"], matching["fn"]),
        "semantic_matches": semantic,
        "file_matches": file_matches,
        "strict_matches": strict,
        "file_localization_accuracy": round(file_matches / semantic, 6) if semantic else 0.0,
        "line_localization_accuracy": round(strict / file_matches, 6) if file_matches else 0.0,
        "end_to_end_localization_accuracy": round(strict / semantic, 6) if semantic else 0.0,
        "matching": matching,
    }


def _tag_findings_by_case(rows: list[dict[str, Any]], field: str, category: str | None = None) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for row in rows:
        case_id = str(row.get("case_id", "case"))
        for finding in row.get(field, []):
            if category is not None and finding.get("category") != category:
                continue
            output.append({
                **finding,
                # This prevents a same-named file in another test case from
                # satisfying a ground-truth match.
                "file_path": f"{case_id}::{finding.get('file_path', '')}",
            })
    return output


def _aggregate_pair(
    expected: list[dict[str, Any]],
    predicted: list[dict[str, Any]],
    *,
    line_tolerance: int,
    require_same_rule_id: bool,
) -> dict[str, Any]:
    matching = match_findings(
        expected,
        predicted,
        line_tolerance=line_tolerance,
        require_same_rule_id=require_same_rule_id,
    )
    semantic = matching["semantic_match_count"]
    file_matches = matching["file_match_count"]
    strict = matching["localization_match_count"]
    return {
        **_prf(matching["tp"], matching["fp"], matching["fn"]),
        "semantic_matches": semantic,
        "file_matches": file_matches,
        "strict_matches": strict,
        "file_localization_accuracy": round(file_matches / semantic, 6) if semantic else 0.0,
        "line_localization_accuracy": round(strict / file_matches, 6) if file_matches else 0.0,
        "end_to_end_localization_accuracy": round(strict / semantic, 6) if semantic else 0.0,
    }


def aggregate_metrics(
    rows: Iterable[dict[str, Any]],
    *,
    line_tolerance: int = 2,
    require_same_rule_id: bool = True,
) -> dict[str, Any]:
    rows = list(rows)
    expected_count = sum(len(row.get("expected_findings", [])) for row in rows)
    predicted_count = sum(len(row.get("predicted_findings", [])) for row in rows)
    expected_flat = _tag_findings_by_case(rows, "expected_findings")
    predicted_flat = _tag_findings_by_case(rows, "predicted_findings")
    overall = _aggregate_pair(
        expected_flat,
        predicted_flat,
        line_tolerance=line_tolerance,
        require_same_rule_id=require_same_rule_id,
    )
    confidence_interval = bootstrap_f1_confidence_interval(
        rows,
        line_tolerance=line_tolerance,
        require_same_rule_id=require_same_rule_id,
    )

    categories: dict[str, Any] = {}
    present_categories = {
        str(finding.get("category", "unknown"))
        for row in rows
        for key in ("expected_findings", "predicted_findings")
        for finding in row.get(key, [])
    }
    for category in sorted(present_categories):
        expected_category = _tag_findings_by_case(rows, "expected_findings", category)
        predicted_category = _tag_findings_by_case(rows, "predicted_findings", category)
        categories[category] = _aggregate_pair(
            expected_category,
            predicted_category,
            line_tolerance=line_tolerance,
            require_same_rule_id=require_same_rule_id,
        )

    failed_cases = sum(row.get("status") in {"failed", "partial"} for row in rows)
    clean_cases = [row for row in rows if row.get("case_type") == "clean"]
    clean_false_positive_cases = sum(bool(row.get("predicted_findings")) for row in clean_cases)
    clean_case_count = len(clean_cases)

    return {
        **overall,
        **confidence_interval,
        "expected_findings": expected_count,
        "predicted_findings": predicted_count,
        "case_count": len(rows),
        "failed_or_partial_cases": failed_cases,
        "case_failure_rate": round(failed_cases / len(rows), 6) if rows else 0.0,
        "clean_case_count": clean_case_count,
        "clean_false_positive_cases": clean_false_positive_cases,
        "clean_case_accuracy": (
            round((clean_case_count - clean_false_positive_cases) / clean_case_count, 6)
            if clean_case_count else None
        ),
        "categories": categories,
        "line_tolerance": line_tolerance,
        "require_same_rule_id": require_same_rule_id,
    }
