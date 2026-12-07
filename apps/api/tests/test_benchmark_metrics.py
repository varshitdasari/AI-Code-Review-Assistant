from benchmarks.metrics import (
    aggregate_metrics,
    bootstrap_f1_confidence_interval,
    score_case,
)


def test_precision_recall_and_f1_are_calculated_from_strict_matches():
    expected = [
        {"category": "security", "rule_id": "SQL_INJECTION", "file_path": "a.py", "line_number": 10}
    ]
    predicted = [
        {"category": "security", "rule_id": "SQL_INJECTION", "file_path": "a.py", "line_number": 10},
        {"category": "security", "rule_id": "PATH_TRAVERSAL", "file_path": "b.py", "line_number": 20},
    ]
    result = score_case(expected, predicted, line_tolerance=2)
    assert result["tp"] == 1
    assert result["fp"] == 1
    assert result["fn"] == 0
    assert result["precision"] == 0.5
    assert result["recall"] == 1.0
    assert round(result["f1"], 6) == round(2 / 3, 6)


def test_localization_scores_separate_file_and_line_accuracy():
    expected = [
        {"category": "security", "rule_id": "SQL_INJECTION", "file_path": "a.py", "line_number": 10}
    ]
    predicted = [
        {"category": "security", "rule_id": "SQL_INJECTION", "file_path": "a.py", "line_number": 13}
    ]
    result = score_case(expected, predicted, line_tolerance=2)
    assert result["file_localization_accuracy"] == 1.0
    assert result["line_localization_accuracy"] == 0.0
    assert result["end_to_end_localization_accuracy"] == 0.0


def test_aggregate_metrics_qualifies_same_file_names_by_case():
    rows = [
        {
            "case_id": "C1",
            "expected_findings": [{"category": "security", "rule_id": "SQL_INJECTION", "file_path": "a.py", "line_number": 3}],
            "predicted_findings": [],
            "status": "completed",
        },
        {
            "case_id": "C2",
            "expected_findings": [],
            "predicted_findings": [{"category": "security", "rule_id": "SQL_INJECTION", "file_path": "a.py", "line_number": 3}],
            "status": "completed",
        },
    ]
    result = aggregate_metrics(rows)
    assert result["tp"] == 0
    assert result["fp"] == 1
    assert result["fn"] == 1
    assert result["case_count"] == 2


def test_clean_case_accuracy_counts_false_positive_cases():
    rows = [
        {"case_id": "CLEAN-1", "case_type": "clean", "expected_findings": [], "predicted_findings": [], "status": "completed"},
        {"case_id": "CLEAN-2", "case_type": "clean", "expected_findings": [], "predicted_findings": [{"category": "security", "rule_id": "SQL_INJECTION", "file_path": "b.py", "line_number": 1}], "status": "completed"},
    ]
    result = aggregate_metrics(rows)
    assert result["clean_case_count"] == 2
    assert result["clean_false_positive_cases"] == 1
    assert result["clean_case_accuracy"] == 0.5


def test_bootstrap_f1_confidence_interval_is_deterministic_with_fixed_seed():
    rows = [
        {
            "case_id": "C1",
            "expected_findings": [{"category": "security", "rule_id": "SQL_INJECTION", "file_path": "a.py", "line_number": 2}],
            "predicted_findings": [{"category": "security", "rule_id": "SQL_INJECTION", "file_path": "a.py", "line_number": 2}],
        },
        {
            "case_id": "C2",
            "expected_findings": [{"category": "quality", "rule_id": "OFF_BY_ONE", "file_path": "b.py", "line_number": 4}],
            "predicted_findings": [],
        },
        {
            "case_id": "C3",
            "expected_findings": [],
            "predicted_findings": [{"category": "security", "rule_id": "SSRF", "file_path": "c.py", "line_number": 7}],
        },
        {
            "case_id": "C4",
            "expected_findings": [
                {"category": "security", "rule_id": "PATH_TRAVERSAL", "file_path": "d.py", "line_number": 5},
                {"category": "quality", "rule_id": "RESOURCE_LEAK", "file_path": "d.py", "line_number": 9},
            ],
            "predicted_findings": [{"category": "security", "rule_id": "PATH_TRAVERSAL", "file_path": "d.py", "line_number": 5}],
        },
    ]
    first = bootstrap_f1_confidence_interval(rows, resamples=1000, seed=1234)
    second = bootstrap_f1_confidence_interval(rows, resamples=1000, seed=1234)
    assert first == second
    assert first["bootstrap_resamples"] == 1000
    assert first["bootstrap_seed"] == 1234
    assert 0 <= first["f1_ci_95_low"] <= first["f1_ci_95_high"] <= 1


def test_aggregate_metrics_includes_raw_counts_and_bootstrap_interval():
    result = aggregate_metrics([
        {
            "case_id": "C1",
            "expected_findings": [{"category": "security", "rule_id": "SQL_INJECTION", "file_path": "a.py", "line_number": 1}],
            "predicted_findings": [{"category": "security", "rule_id": "SQL_INJECTION", "file_path": "a.py", "line_number": 1}],
        },
        {
            "case_id": "C2",
            "expected_findings": [{"category": "quality", "rule_id": "OFF_BY_ONE", "file_path": "b.py", "line_number": 2}],
            "predicted_findings": [{"category": "quality", "rule_id": "OFF_BY_ONE", "file_path": "b.py", "line_number": 2}],
        },
    ])
    assert (result["tp"], result["fp"], result["fn"]) == (2, 0, 0)
    assert result["f1_ci_95_low"] == result["f1_ci_95_high"] == 1.0
    assert result["bootstrap_resamples"] == 1000
