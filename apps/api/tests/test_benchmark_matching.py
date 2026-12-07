from benchmarks.matching import match_findings


def _finding(path="src/a.py", line=10, category="security", rule="SQL_INJECTION"):
    return {
        "file_path": path,
        "line_number": line,
        "category": category,
        "rule_id": rule,
    }


def test_strict_match_requires_same_file_category_rule_and_line_tolerance():
    expected = [_finding(line=10)]
    predicted = [_finding(line=12)]
    result = match_findings(expected, predicted, line_tolerance=2)
    assert result["tp"] == 1
    assert result["fp"] == 0
    assert result["fn"] == 0


def test_wrong_file_is_not_a_strict_localization_match():
    result = match_findings([_finding()], [_finding(path="src/b.py")], line_tolerance=2)
    assert result["semantic_match_count"] == 1
    assert result["file_match_count"] == 0
    assert result["tp"] == 0
    assert result["fp"] == 1
    assert result["fn"] == 1


def test_wrong_line_outside_tolerance_is_not_a_strict_match():
    result = match_findings([_finding(line=10)], [_finding(line=13)], line_tolerance=2)
    assert result["file_match_count"] == 1
    assert result["tp"] == 0
    assert result["fp"] == 1
    assert result["fn"] == 1


def test_category_mismatch_does_not_match():
    result = match_findings(
        [_finding(category="security")],
        [_finding(category="quality")],
        line_tolerance=2,
    )
    assert result["tp"] == 0


def test_security_and_quality_rule_aliases_are_normalized():
    alias_pairs = [
        ("SQL_INJECTION", "CWE-89"),
        ("OFF_BY_ONE", "OFF_BY_ONE_ERROR"),
        ("DIVISION_BY_ZERO", "DIVIDE_BY_ZERO"),
        ("UNBOUNDED_EXPONENTIAL_BACKOFF", "UNBOUNDED_RETRY_BACKOFF"),
    ]
    for canonical, alias in alias_pairs:
        category = "security" if canonical == "SQL_INJECTION" else "quality"
        result = match_findings(
            [_finding(rule=canonical, category=category)],
            [_finding(rule=alias, category=category)],
            line_tolerance=0,
        )
        assert result["tp"] == 1, alias


def test_one_prediction_cannot_match_two_expected_findings():
    expected = [_finding(line=10), _finding(line=11)]
    predicted = [_finding(line=10)]
    result = match_findings(expected, predicted, line_tolerance=2)
    assert result["tp"] == 1
    assert result["fn"] == 1
