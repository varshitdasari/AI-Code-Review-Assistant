"""Load and validate the versioned JSONL benchmark dataset."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from benchmarks.rules import ALL_RULE_IDS, RULE_IDS_BY_CATEGORY
from benchmarks.schemas import DatasetCase


class DatasetValidationError(ValueError):
    pass


def load_dataset(path: str | Path) -> list[DatasetCase]:
    dataset_path = Path(path)
    if not dataset_path.is_file():
        raise FileNotFoundError(f"Benchmark dataset not found: {dataset_path}")

    cases: list[DatasetCase] = []
    errors: list[str] = []
    for line_number, raw_line in enumerate(
        dataset_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not raw_line.strip() or raw_line.lstrip().startswith("#"):
            continue
        try:
            cases.append(DatasetCase.model_validate_json(raw_line))
        except Exception as exc:
            errors.append(f"line {line_number}: {exc}")

    if errors:
        raise DatasetValidationError("Dataset validation failed:\n" + "\n".join(errors))
    unknown_rules = sorted({
        finding.rule_id
        for case in cases
        for finding in case.expected_findings
        if finding.rule_id not in ALL_RULE_IDS
    })
    if unknown_rules:
        raise DatasetValidationError(
            "Dataset contains unknown canonical rule_id values: " + ", ".join(unknown_rules)
        )
    category_mismatches = sorted({
        f"{finding.rule_id} ({finding.category})"
        for case in cases
        for finding in case.expected_findings
        if finding.rule_id in ALL_RULE_IDS
        and finding.rule_id not in RULE_IDS_BY_CATEGORY[finding.category]
    })
    if category_mismatches:
        raise DatasetValidationError(
            "Dataset rule_id does not belong to its finding category: "
            + ", ".join(category_mismatches)
        )
    if not cases:
        raise DatasetValidationError("Dataset is empty")

    case_ids = [case.case_id for case in cases]
    if len(case_ids) != len(set(case_ids)):
        raise DatasetValidationError("case_id values must be unique")
    versions = {case.dataset_version for case in cases}
    if len(versions) != 1:
        raise DatasetValidationError("All cases in a dataset file must use one dataset_version")
    return cases


def validate_canonical_dataset(cases: Iterable[DatasetCase]) -> None:
    rows = list(cases)
    dev_count = sum(case.split == "dev" for case in rows)
    holdout_count = sum(case.split == "holdout" for case in rows)
    if len(rows) != 50 or dev_count != 30 or holdout_count != 20:
        raise DatasetValidationError(
            "Canonical Phase 4 dataset must contain exactly 50 cases: "
            f"30 dev and 20 holdout; found {len(rows)} total, {dev_count} dev, "
            f"{holdout_count} holdout"
        )

    expected_counts = {
        "security": 28,
        "quality": 12,
        "clean": 10,
    }
    actual_counts = {
        name: sum(case.case_type == name for case in rows)
        for name in expected_counts
    }
    if actual_counts != expected_counts:
        raise DatasetValidationError(
            f"Canonical category distribution mismatch: {actual_counts}"
        )
    rag_cases = [case for case in rows if case.rag_context]
    rag_count = len(rag_cases)
    clean_rag_cases = [case for case in rag_cases if case.case_type == "clean"]
    clean_rag_count = len(clean_rag_cases)
    rag_splits = {case.split for case in rag_cases}
    clean_rag_splits = {case.split for case in clean_rag_cases}
    positive_rag_splits = {
        case.split for case in rag_cases if case.case_type in {"security", "quality"}
    }
    if rag_count < 15 or rag_splits != {"dev", "holdout"}:
        raise DatasetValidationError(
            "Canonical dataset needs at least 15 rag_context cases spread across dev and holdout; "
            f"found {rag_count} cases in {sorted(rag_splits)}"
        )
    if (
        clean_rag_count < 3
        or clean_rag_splits != {"dev", "holdout"}
        or positive_rag_splits != {"dev", "holdout"}
    ):
        raise DatasetValidationError(
            "Canonical dataset needs at least 3 clean RAG cases and positive RAG cases "
            "in both dev and holdout"
        )
    multi_finding_cases = [case for case in rows if len(case.expected_findings) > 1]
    multi_dev = sum(case.split == "dev" for case in multi_finding_cases)
    multi_holdout = sum(case.split == "holdout" for case in multi_finding_cases)
    if len(multi_finding_cases) < 6 or multi_dev < 4 or multi_holdout < 2:
        raise DatasetValidationError(
            "Canonical dataset needs at least 6 multi-finding cases (4 dev, 2 holdout); "
            f"found {len(multi_finding_cases)} total, {multi_dev} dev, {multi_holdout} holdout"
        )
