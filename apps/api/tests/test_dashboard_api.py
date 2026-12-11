import json
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.api.v1 import dashboard
from app.api.v1.dashboard_utils import read_run_summary


def make_summary(
    *,
    run_id: str,
    split: str = "dev",
    model_id: str = "model-a",
    failure_rate: float = 0.0,
    ablation_count: int = 4,
) -> dict:
    model = {
        "model_id": model_id,
        "display_name": model_id.upper(),
        "provider": "local",
        "model": "test-model",
        "variant": "critic_on_rag_on",
        "case_count": 20,
        "tp": 8,
        "fp": 1,
        "fn": 2,
        "precision": 0.888,
        "recall": 0.8,
        "f1": 0.842,
        "f1_ci_95_low": 0.7,
        "f1_ci_95_high": 0.9,
        "file_localization_accuracy": 0.95,
        "line_localization_accuracy": 0.9,
        "judge_mean_explanation_quality": 4.2,
        "case_failure_rate": failure_rate,
        "failed_or_partial_cases": int(20 * failure_rate),
        "expected_findings": 10,
        "predicted_findings": 9,
        "clean_case_accuracy": 0.95,
    }
    ablations = [
        {
            "model_id": model_id,
            "display_name": model_id.upper(),
            "variant": variant,
            "critic_enabled": critic,
            "rag_enabled": rag,
            "tp": 8,
            "fp": 1,
            "fn": 2,
            "precision": 0.888,
            "recall": 0.8,
            "f1": 0.842,
            "case_failure_rate": failure_rate,
        }
        for variant, critic, rag in [
            ("critic_off_rag_off", False, False),
            ("critic_off_rag_on", False, True),
            ("critic_on_rag_off", True, False),
            ("critic_on_rag_on", True, True),
        ][:ablation_count]
    ]
    return {
        "run_id": run_id,
        "split": split,
        "model_comparison": [model],
        "ablation": ablations,
        "judge_mean_explanation_quality": 4.2,
        "judge_errors": [],
    }


def write_run(reports_dir: Path, payload: dict, folder_name: str | None = None) -> Path:
    run_dir = reports_dir / (folder_name or payload["run_id"])
    run_dir.mkdir(parents=True, exist_ok=True)
    summary_path = run_dir / "summary.json"
    summary_path.write_text(json.dumps(payload), encoding="utf-8")
    return summary_path


def test_read_run_summary_maps_model_and_ablation_metrics(tmp_path: Path):
    path = write_run(tmp_path, make_summary(run_id="run-123", ablation_count=4))

    result = read_run_summary(path)

    assert result is not None
    assert result["run_id"] == "run-123"
    assert result["split"] == "dev"
    assert result["models"][0]["f1"] == 0.842
    assert result["models"][0]["f1_ci_95_low"] == 0.7
    assert result["models"][0]["line_localization_accuracy"] == 0.9
    assert result["models"][0]["case_failure_rate"] == 0.0
    assert result["models"][0]["failed_or_partial_cases"] == 0
    assert result["models"][0]["expected_findings"] == 10
    assert result["models"][0]["predicted_findings"] == 9
    assert result["models"][0]["clean_case_accuracy"] == 0.95
    assert result["models"][0]["is_valid"] is True
    assert result["is_valid"] is True
    assert len(result["ablations"]) == 4
    assert result["ablations"][0]["critic_enabled"] is False
    assert result["judge_error_count"] == 0


def test_read_run_summary_marks_failure_rate_above_ten_percent_invalid(tmp_path: Path):
    path = write_run(tmp_path, make_summary(run_id="run-invalid", failure_rate=0.11))

    result = read_run_summary(path)

    assert result is not None
    assert result["is_valid"] is False
    assert result["models"][0]["is_valid"] is False
    assert result["case_failure_rate"] == 0.11


def test_read_run_summary_ten_percent_failure_rate_is_valid(tmp_path: Path):
    path = write_run(tmp_path, make_summary(run_id="run-boundary", failure_rate=0.10))
    result = read_run_summary(path)
    assert result is not None
    assert result["is_valid"] is True


def test_read_run_summary_missing_failure_rate_is_not_certified_valid(tmp_path: Path):
    payload = make_summary(run_id="run-old")
    del payload["model_comparison"][0]["case_failure_rate"]
    path = write_run(tmp_path, payload)

    result = read_run_summary(path)

    assert result is not None
    assert result["is_valid"] is False
    assert result["models"][0]["is_valid"] is False


def test_read_run_summary_skips_invalid_json(tmp_path: Path):
    run_dir = tmp_path / "bad-run"
    run_dir.mkdir()
    path = run_dir / "summary.json"
    path.write_text("not json", encoding="utf-8")
    assert read_run_summary(path) is None


def test_evaluations_filters_by_split_and_model_id(tmp_path: Path, monkeypatch):
    write_run(tmp_path, make_summary(run_id="dev-run", split="dev"))
    write_run(tmp_path, make_summary(run_id="holdout-run", split="holdout"))
    monkeypatch.setattr(dashboard, "find_reports_directory", lambda: tmp_path)

    result = dashboard.dashboard_evaluations(
        limit=10, offset=0, split="holdout", model_id="model-a"
    )

    assert result.count == 1
    assert len(result.items) == 1
    assert result.items[0].run_id == "holdout-run"
    assert result.items[0].models[0].model_id == "model-a"


def test_evaluations_uses_bounded_pagination(tmp_path: Path, monkeypatch):
    for index in range(5):
        write_run(tmp_path, make_summary(run_id=f"run-{index}"))
    monkeypatch.setattr(dashboard, "find_reports_directory", lambda: tmp_path)

    result = dashboard.dashboard_evaluations(limit=2, offset=1, split=None, model_id=None)

    assert result.count == 5
    assert result.limit == 2
    assert result.offset == 1
    assert len(result.items) == 2


def test_evaluation_detail_returns_model_comparison_and_ablations(tmp_path: Path, monkeypatch):
    write_run(tmp_path, make_summary(run_id="run-detail", ablation_count=4))
    monkeypatch.setattr(dashboard, "find_reports_directory", lambda: tmp_path)

    result = dashboard.dashboard_evaluation_detail("run-detail")

    assert result.run_id == "run-detail"
    assert result.models[0].model_id == "model-a"
    assert len(result.ablations) == 4


@pytest.mark.parametrize("unsafe_run_id", ["../../etc/passwd", "..%2F..%2Fsecret", "run/../secret"])
def test_evaluation_detail_rejects_path_traversal(tmp_path: Path, monkeypatch, unsafe_run_id):
    monkeypatch.setattr(dashboard, "find_reports_directory", lambda: tmp_path)

    with pytest.raises(HTTPException) as error:
        dashboard.dashboard_evaluation_detail(unsafe_run_id)

    assert error.value.status_code == 400


def test_evaluation_detail_returns_404_for_unknown_run(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(dashboard, "find_reports_directory", lambda: tmp_path)

    with pytest.raises(HTTPException) as error:
        dashboard.dashboard_evaluation_detail("not-found")

    assert error.value.status_code == 404


def test_evaluation_detail_rejects_symlink_escape(tmp_path: Path, monkeypatch):
    reports_dir = tmp_path / "reports"
    outside_dir = tmp_path / "outside"
    reports_dir.mkdir()
    outside_dir.mkdir()
    outside_summary = outside_dir / "summary.json"
    outside_summary.write_text(json.dumps(make_summary(run_id="linked-run")), encoding="utf-8")
    try:
        (reports_dir / "linked-run").symlink_to(outside_dir, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Creating directory symlinks is not permitted on this Windows configuration")
    monkeypatch.setattr(dashboard, "find_reports_directory", lambda: reports_dir)

    with pytest.raises(HTTPException) as error:
        dashboard.dashboard_evaluation_detail("linked-run")

    assert error.value.status_code == 404


def test_evaluations_skips_corrupt_summaries(tmp_path: Path, monkeypatch):
    write_run(tmp_path, make_summary(run_id="good-run"))
    bad_dir = tmp_path / "bad-run"
    bad_dir.mkdir()
    (bad_dir / "summary.json").write_text("{bad", encoding="utf-8")
    monkeypatch.setattr(dashboard, "find_reports_directory", lambda: tmp_path)

    result = dashboard.dashboard_evaluations(limit=10, offset=0, split=None, model_id=None)

    assert result.count == 1
    assert [item.run_id for item in result.items] == ["good-run"]
