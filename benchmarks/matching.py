"""One-to-one ground-truth matching with explicit localization rules."""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import PurePosixPath
from typing import Any

from benchmarks.rules import RULE_ALIASES, normalize_rule_id


def canonical_path(value: str) -> str:
    normalized = value.replace("\\", "/").strip()
    normalized = re.sub(r"/+", "/", normalized)
    return str(PurePosixPath(normalized)).lstrip("./")


def canonical_rule(value: str) -> str:
    return normalize_rule_id(value)


def _category_finding(prediction: dict[str, Any], expected: dict[str, Any]) -> bool:
    return str(prediction.get("category", "")).casefold() == str(
        expected.get("category", "")
    ).casefold()


def _rule_finding(prediction: dict[str, Any], expected: dict[str, Any]) -> bool:
    return canonical_rule(str(prediction.get("rule_id", ""))) == canonical_rule(
        str(expected.get("rule_id", ""))
    )


def _max_cardinality_matching(
    expected: list[dict[str, Any]],
    predicted: list[dict[str, Any]],
    edge_predicate,
) -> list[tuple[int, int]]:
    """Kuhn augmenting-path matching; each finding can match only once."""
    edges: dict[int, list[int]] = defaultdict(list)
    for expected_index, truth in enumerate(expected):
        candidates = [
            prediction_index
            for prediction_index, prediction in enumerate(predicted)
            if edge_predicate(prediction, truth)
        ]
        candidates.sort(
            key=lambda prediction_index: (
                abs(int(predicted[prediction_index].get("line_number", 10**9)) - int(truth.get("line_number", 10**9))),
                canonical_path(str(predicted[prediction_index].get("file_path", "")))
                != canonical_path(str(truth.get("file_path", ""))),
                prediction_index,
            )
        )
        edges[expected_index] = candidates

    prediction_to_expected: dict[int, int] = {}

    def visit(expected_index: int, seen: set[int]) -> bool:
        for prediction_index in edges[expected_index]:
            if prediction_index in seen:
                continue
            seen.add(prediction_index)
            previous = prediction_to_expected.get(prediction_index)
            if previous is None or visit(previous, seen):
                prediction_to_expected[prediction_index] = expected_index
                return True
        return False

    for expected_index in range(len(expected)):
        visit(expected_index, set())
    return sorted(
        ((expected_index, prediction_index) for prediction_index, expected_index in prediction_to_expected.items()),
        key=lambda pair: (pair[0], pair[1]),
    )


def match_findings(
    expected: list[dict[str, Any]],
    predicted: list[dict[str, Any]],
    *,
    line_tolerance: int = 2,
    require_same_rule_id: bool = True,
) -> dict[str, Any]:
    """Return semantic, file, and strict (file+line) one-to-one matches.

    Strict F1 requires matching category and rule family, identical normalized
    file path, and an absolute line difference <= line_tolerance. This is the
    objective benchmark match used for TP/FP/FN.
    """
    def semantic_edge(prediction: dict[str, Any], truth: dict[str, Any]) -> bool:
        if not _category_finding(prediction, truth):
            return False
        return not require_same_rule_id or _rule_finding(prediction, truth)

    def file_edge(prediction: dict[str, Any], truth: dict[str, Any]) -> bool:
        return semantic_edge(prediction, truth) and canonical_path(
            str(prediction.get("file_path", ""))
        ) == canonical_path(str(truth.get("file_path", "")))

    def strict_edge(prediction: dict[str, Any], truth: dict[str, Any]) -> bool:
        if not file_edge(prediction, truth):
            return False
        try:
            difference = abs(int(prediction.get("line_number", -10**9)) - int(truth.get("line_number", 10**9)))
        except (TypeError, ValueError):
            return False
        return difference <= line_tolerance

    semantic = _max_cardinality_matching(expected, predicted, semantic_edge)
    file_matches = _max_cardinality_matching(expected, predicted, file_edge)
    strict = _max_cardinality_matching(expected, predicted, strict_edge)

    return {
        "semantic_matches": [
            {"expected_index": e, "predicted_index": p} for e, p in semantic
        ],
        "file_matches": [
            {"expected_index": e, "predicted_index": p} for e, p in file_matches
        ],
        "strict_matches": [
            {"expected_index": e, "predicted_index": p} for e, p in strict
        ],
        "tp": len(strict),
        "fp": len(predicted) - len(strict),
        "fn": len(expected) - len(strict),
        "semantic_match_count": len(semantic),
        "file_match_count": len(file_matches),
        "localization_match_count": len(strict),
    }
