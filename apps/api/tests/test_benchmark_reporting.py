from pathlib import Path

from benchmarks.reporting import write_markdown_report


def test_model_comparison_markdown_table_has_matching_column_counts(tmp_path):
    report = tmp_path / "report.md"
    row = {
        "display_name": "Model A",
        "provider": "openai_compatible",
        "case_count": 30,
        "tp": 12,
        "fp": 3,
        "fn": 4,
        "precision": 0.8,
        "recall": 0.7,
        "f1": 0.746667,
        "f1_ci_95_low": 0.61,
        "f1_ci_95_high": 0.83,
        "bootstrap_resamples": 1000,
        "bootstrap_seed": 42,
        "file_localization_accuracy": 0.9,
        "line_localization_accuracy": 0.8,
        "judge_mean_explanation_quality": 4.2,
        "estimated_cost_usd": 0.0123,
        "case_failure_rate": 0.0,
        "mean_latency_ms": 123.4,
        "input_tokens": 100,
        "output_tokens": 200,
    }
    write_markdown_report(
        report,
        run_id="test-run",
        split="dev",
        model_rows=[row],
        ablation_rows=[],
        judge_mean=4.2,
        judge_model_name="Judge",
    )
    table_lines = [line for line in report.read_text(encoding="utf-8").splitlines() if line.startswith("|")]
    assert len(table_lines[0].strip("|").split("|")) == 18
    assert len(table_lines[1].strip("|").split("|")) == 18
    assert len(table_lines[2].strip("|").split("|")) == 18
    content = report.read_text(encoding="utf-8")
    assert "| 12 | 3 | 4 | 0.800 | 0.700 | 0.747 | [0.610, 0.830] |" in content
    assert "Holdout has 20 cases; differences of a few F1 points between models are not statistically meaningful." in content


def test_metrics_csv_puts_tp_fp_fn_and_bootstrap_ci_next_to_prf(tmp_path):
    import csv

    from benchmarks.reporting import write_csv

    target = tmp_path / "metrics.csv"
    write_csv(target, [{
        "model_id": "candidate",
        "case_count": 20,
        "tp": 8,
        "fp": 2,
        "fn": 2,
        "precision": 0.8,
        "recall": 0.8,
        "f1": 0.8,
        "f1_ci_95_low": 0.6,
        "f1_ci_95_high": 0.9,
        "bootstrap_resamples": 1000,
        "bootstrap_seed": 42,
    }])
    with target.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        row = next(reader)
        fields = reader.fieldnames
    expected_order = ["case_count", "tp", "fp", "fn", "precision", "recall", "f1", "f1_ci_95_low", "f1_ci_95_high"]
    positions = [fields.index(field) for field in expected_order]
    assert positions == sorted(positions)
    assert (row["tp"], row["fp"], row["fn"]) == ("8", "2", "2")
    assert row["f1_ci_95_low"] == "0.6"
