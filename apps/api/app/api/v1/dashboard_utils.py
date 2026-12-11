from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Phase 4 run IDs are timestamp + short hash, but the wider safe alphabet also
# permits the simple IDs used by tests and compatible future report producers.
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
CASE_FAILURE_RATE_LIMIT = 0.10


def find_reports_directory() -> Path:
    """Find the mounted reports directory in Docker or a local checkout."""
    configured = os.getenv("BENCHMARK_REPORTS_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "benchmarks" / "reports"
        if candidate.is_dir():
            return candidate.resolve()
    return Path("/workspace/benchmarks/reports").resolve()


def resolve_run_summary_path(reports_dir: Path, run_id: str) -> Path | None:
    """Resolve one report summary while preventing traversal and symlink escape."""
    if not RUN_ID_PATTERN.fullmatch(run_id):
        return None

    try:
        root = reports_dir.resolve(strict=True)
        candidate = (root / run_id / "summary.json").resolve(strict=True)
        candidate.relative_to(root)
    except (OSError, RuntimeError, ValueError):
        return None

    return candidate if candidate.is_file() else None


def _is_valid_case_rate(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and 0.0 <= float(value) <= CASE_FAILURE_RATE_LIMIT
    )


def _model_summary(item: dict[str, Any]) -> dict[str, Any]:
    case_failure_rate = item.get("case_failure_rate")
    return {
        "model_id": item.get("model_id"),
        "display_name": item.get("display_name"),
        "provider": item.get("provider"),
        "model": item.get("model"),
        "variant": item.get("variant"),
        "case_count": item.get("case_count"),
        "tp": item.get("tp"),
        "fp": item.get("fp"),
        "fn": item.get("fn"),
        "precision": item.get("precision"),
        "recall": item.get("recall"),
        "f1": item.get("f1"),
        "f1_ci_95_low": item.get("f1_ci_95_low"),
        "f1_ci_95_high": item.get("f1_ci_95_high"),
        "file_localization_accuracy": item.get("file_localization_accuracy"),
        "line_localization_accuracy": item.get("line_localization_accuracy"),
        "judge_mean_explanation_quality": item.get("judge_mean_explanation_quality"),
        "case_failure_rate": case_failure_rate,
        "failed_or_partial_cases": item.get("failed_or_partial_cases"),
        "expected_findings": item.get("expected_findings"),
        "predicted_findings": item.get("predicted_findings"),
        "clean_case_accuracy": item.get("clean_case_accuracy"),
        # Missing failure-rate data is not enough to certify a run as valid.
        "is_valid": _is_valid_case_rate(case_failure_rate),
    }


def read_run_summary(summary_path: Path) -> dict[str, Any] | None:
    """Read public aggregate metrics from a Phase 4 summary file."""
    try:
        payload = json.loads(summary_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        logger.warning("Skipping unreadable benchmark summary: %s", summary_path)
        return None

    if not isinstance(payload, dict):
        logger.warning("Skipping benchmark summary with an invalid root: %s", summary_path)
        return None

    raw_models = payload.get("model_comparison", [])
    raw_ablations = payload.get("ablation", [])
    if not isinstance(raw_models, list) or not isinstance(raw_ablations, list):
        logger.warning("Skipping benchmark summary with invalid result arrays: %s", summary_path)
        return None

    models = [_model_summary(item) for item in raw_models if isinstance(item, dict)]
    ablations = []
    for item in raw_ablations:
        if not isinstance(item, dict):
            continue
        ablations.append({
            "model_id": item.get("model_id"),
            "display_name": item.get("display_name"),
            "variant": item.get("variant"),
            "critic_enabled": item.get("critic_enabled"),
            "rag_enabled": item.get("rag_enabled"),
            "tp": item.get("tp"),
            "fp": item.get("fp"),
            "fn": item.get("fn"),
            "precision": item.get("precision"),
            "recall": item.get("recall"),
            "f1": item.get("f1"),
            "case_failure_rate": item.get("case_failure_rate"),
            "failed_or_partial_cases": item.get("failed_or_partial_cases"),
            "expected_findings": item.get("expected_findings"),
            "predicted_findings": item.get("predicted_findings"),
            "clean_case_accuracy": item.get("clean_case_accuracy"),
            "is_valid": _is_valid_case_rate(item.get("case_failure_rate")),
        })

    # A run is considered valid only if every included model result has a
    # measurable case failure rate at or below the 10% threshold.
    is_valid = bool(models) and all(model["is_valid"] for model in models)
    primary = models[0] if models else {}

    return {
        "run_id": payload.get("run_id") or summary_path.parent.name,
        "split": payload.get("split"),
        "models": models,
        "ablations": ablations,
        "case_failure_rate": primary.get("case_failure_rate"),
        "failed_or_partial_cases": primary.get("failed_or_partial_cases"),
        "expected_findings": primary.get("expected_findings"),
        "predicted_findings": primary.get("predicted_findings"),
        "clean_case_accuracy": primary.get("clean_case_accuracy"),
        "is_valid": is_valid,
        "judge_mean_explanation_quality": payload.get("judge_mean_explanation_quality"),
        "judge_error_count": len(payload.get("judge_errors") or []),
        "source_file": "summary.json",
    }
