import argparse
import json
from pathlib import Path

from benchmarks.runner import run_benchmark


def test_runner_writes_reproducible_reports_without_external_model_calls(tmp_path, monkeypatch):
    import benchmarks.runner as runner

    dataset = tmp_path / "small.jsonl"
    case = {
        "dataset_version": "test-1",
        "case_id": "TEST-001",
        "split": "dev",
        "case_type": "clean",
        "language": "python",
        "file_path": "app/clean.py",
        "source_code": "def value():\n    return 1\n",
        "changed_lines": [1, 2],
        "expected_findings": [],
        "rag_context": [],
        "notes": "test",
    }
    dataset.write_text(json.dumps(case) + "\n", encoding="utf-8")

    model_config = tmp_path / "models.json"
    model_config.write_text(json.dumps({
        "config_version": "test-1",
        "defaults": {"temperature": 0, "line_tolerance": 2, "min_confidence": 0.65},
        "models": [{
            "id": "fake", "display_name": "Fake model", "provider": "openai_compatible",
            "base_url": "http://localhost:1234/v1", "model": "fake-v1",
            "api_key_env": None, "enabled": True,
        }],
        "judge": None,
    }), encoding="utf-8")

    def fake_review(case_obj, model, **kwargs):
        return {
            "case_id": case_obj.case_id,
            "predicted_findings": [],
            "static_findings": [],
            "raw_outputs": [],
            "errors": [],
            "status": "completed",
            "latency_ms": 0,
            "wall_time_ms": 1,
            "input_tokens": 0,
            "output_tokens": 0,
            "critic_enabled": kwargs["critic_enabled"],
            "rag_enabled": kwargs["rag_enabled"],
            "rag_context_items": 0,
        }

    monkeypatch.setattr(runner, "run_review_case", fake_review)
    args = argparse.Namespace(
        dataset=str(dataset), model_config=str(model_config), output_dir=str(tmp_path / "reports"),
        split="dev", confirm_holdout=False, model_id=None, run_ablations=False,
        skip_judge=True, judge_audit_sample_size=5, judge_audit_seed=2026,
    )
    run_dir = run_benchmark(args)
    assert (run_dir / "metadata.json").is_file()
    assert (run_dir / "case_results.jsonl").is_file()
    assert (run_dir / "raw_outputs.jsonl").is_file()
    assert (run_dir / "metrics.csv").is_file()
    assert (run_dir / "model_comparison.csv").is_file()
    assert (run_dir / "ablation.csv").is_file()
    assert (run_dir / "report.md").is_file()
    metadata = json.loads((run_dir / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["temperature"] == 0
    assert metadata["dataset_sha256"]
    assert metadata["models"][0]["model"] == "fake-v1"
    assert set(metadata["prompt_sha256"]) == {"review_security", "review_quality", "critic", "judge"}
    assert all(len(value) == 64 for value in metadata["prompt_sha256"].values())


def test_runner_requires_explicit_confirmation_for_all_split(tmp_path):
    dataset = tmp_path / "dev_only.jsonl"
    dataset.write_text(json.dumps({
        "dataset_version": "test-1", "case_id": "TEST-001", "split": "dev",
        "case_type": "clean", "language": "python", "file_path": "app/a.py",
        "source_code": "x = 1\n", "changed_lines": [1], "expected_findings": [],
        "rag_context": [], "notes": "test"
    }) + "\n", encoding="utf-8")
    args = argparse.Namespace(
        dataset=str(dataset), model_config=str(tmp_path / "not-read-yet.json"),
        output_dir=str(tmp_path / "reports"), split="all", confirm_holdout=False,
        model_id=None, run_ablations=False, skip_judge=True,
        judge_audit_sample_size=5, judge_audit_seed=2026,
    )
    import pytest
    with pytest.raises(ValueError, match="confirm-holdout"):
        run_benchmark(args)
