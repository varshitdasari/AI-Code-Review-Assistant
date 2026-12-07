from pathlib import Path

import json

import pytest

from benchmarks.dataset_loader import (
    DatasetValidationError,
    load_dataset,
    validate_canonical_dataset,
)


ROOT = Path(__file__).resolve().parents[3]
DATASET = ROOT / "datasets" / "phase4" / "code_review_benchmark_v1.jsonl"


def test_phase4_dataset_has_50_cases_and_expected_split_counts():
    cases = load_dataset(DATASET)
    validate_canonical_dataset(cases)
    assert len(cases) == 50
    assert {case.dataset_version for case in cases} == {"1.1.0"}
    assert sum(case.split == "dev" for case in cases) == 30
    assert sum(case.split == "holdout" for case in cases) == 20
    assert sum(case.case_type == "security" for case in cases) == 28
    assert sum(case.case_type == "quality" for case in cases) == 12
    assert sum(case.case_type == "clean" for case in cases) == 10
    rag_cases = [case for case in cases if case.rag_context]
    assert len(rag_cases) >= 15
    assert {case.split for case in rag_cases} == {"dev", "holdout"}
    clean_rag_cases = [case for case in rag_cases if case.case_type == "clean"]
    positive_rag_cases = [case for case in rag_cases if case.case_type in {"security", "quality"}]
    assert len(clean_rag_cases) >= 3
    assert {case.split for case in clean_rag_cases} == {"dev", "holdout"}
    assert {case.split for case in positive_rag_cases} == {"dev", "holdout"}

    multi_cases = [case for case in cases if len(case.expected_findings) > 1]
    assert len(multi_cases) >= 6
    assert sum(case.split == "dev" for case in multi_cases) == 4
    assert sum(case.split == "holdout" for case in multi_cases) == 2

    long_partial = [
        case for case in cases
        if 15 <= len(case.source_code.splitlines()) <= 30
        and len(case.changed_lines) < len(case.source_code.splitlines())
    ]
    assert len(long_partial) >= 4
    assert sum(case.split == "dev" for case in long_partial) == 2
    assert sum(case.split == "holdout" for case in long_partial) == 2


def test_every_expected_finding_points_to_the_exact_source_file_and_changed_line():
    cases = load_dataset(DATASET)
    for case in cases:
        source_lines = case.source_code.splitlines()
        for finding in case.expected_findings:
            assert finding.file_path == case.file_path
            assert finding.line_number in case.changed_lines
            assert source_lines[finding.line_number - 1].strip()


def test_dataset_loader_rejects_duplicate_case_ids(tmp_path):
    one = load_dataset(DATASET)[0].model_dump_json()
    target = tmp_path / "duplicate.jsonl"
    target.write_text(one + "\n" + one + "\n", encoding="utf-8")
    with pytest.raises(DatasetValidationError, match="unique"):
        load_dataset(target)


def test_static_prefilter_does_not_flag_any_clean_negative_case():
    from app.services.static_prefilter import run_static_prefilter

    cases = load_dataset(DATASET)
    clean_cases = [case for case in cases if case.case_type == "clean"]
    assert len(clean_cases) == 10
    for case in clean_cases:
        findings = run_static_prefilter(case.file_path, case.source_code, case.changed_lines)
        assert findings == [], case.case_id


def test_dataset_case_rejects_expected_finding_category_mismatch():
    from benchmarks.schemas import DatasetCase

    source = {
        "dataset_version": "test-1",
        "case_id": "TEST-SEC-001",
        "split": "dev",
        "case_type": "security",
        "language": "python",
        "file_path": "app/a.py",
        "source_code": "value = input()\n",
        "changed_lines": [1],
        "expected_findings": [{
            "category": "quality",
            "rule_id": "BAD_RULE",
            "file_path": "app/a.py",
            "line_number": 1,
            "title": "Incorrect category",
        }],
        "rag_context": [],
        "notes": "invalid test fixture",
    }
    with pytest.raises(ValueError, match="case_type must match"):
        DatasetCase.model_validate(source)


def test_dataset_loader_rejects_unknown_canonical_rule_id(tmp_path):
    record = json.loads(DATASET.read_text(encoding="utf-8").splitlines()[0])
    record["expected_findings"][0]["rule_id"] = "UNKNOWN_BENCHMARK_RULE"
    target = tmp_path / "unknown_rule.jsonl"
    target.write_text(json.dumps(record) + "\n", encoding="utf-8")
    with pytest.raises(DatasetValidationError, match="unknown canonical rule_id"):
        load_dataset(target)
