from pathlib import Path

from benchmarks.judge_audit import calculate_agreement, create_audit_sheet


def test_judge_audit_calculates_human_agreement(tmp_path):
    audit = tmp_path / "audit.csv"
    audit.write_text(
        "model_id,case_id,finding_id,judge_score,human_score,human_notes\n"
        "model-a,C1,F1,4,5,good\n"
        "model-b,C2,F2,3,3,exact\n",
        encoding="utf-8",
    )
    result = calculate_agreement(audit)
    assert result["n"] == 2
    assert result["mae"] == 0.5
    assert result["within_one_point"] == 1.0
    assert result["exact_agreement"] == 0.5


def test_audit_sheet_uses_deterministic_sampling_and_keeps_model_id(tmp_path):
    source = tmp_path / "scores.jsonl"
    source.write_text(
        '{"model_id":"model-a","scores":[{"case_id":"C1","finding_id":"F1","explanation_quality":4}]}'
        '\n{"model_id":"model-b","scores":[{"case_id":"C2","finding_id":"F2","explanation_quality":3}]}\n',
        encoding="utf-8",
    )
    target = tmp_path / "audit.csv"
    count = create_audit_sheet(source, target, sample_size=1, seed=7)
    assert count == 1
    assert "model_id" in target.read_text(encoding="utf-8-sig").splitlines()[0]
    assert "human_score" in target.read_text(encoding="utf-8-sig")
