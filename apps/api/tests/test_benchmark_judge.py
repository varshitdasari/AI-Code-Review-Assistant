from pathlib import Path

from benchmarks.dataset_loader import load_dataset
from benchmarks.llm_judge import judge_case
from benchmarks.schemas import ModelProfile

ROOT = Path(__file__).resolve().parents[3]
DATASET = ROOT / "datasets" / "phase4" / "code_review_benchmark_v1.jsonl"


def test_judge_scores_explanation_quality_without_receiving_ground_truth(monkeypatch):
    import benchmarks.llm_judge as judge_module

    case = next(item for item in load_dataset(DATASET) if item.case_id == "DEV-SEC-001")
    profile = ModelProfile(
        id="independent-judge", display_name="Independent judge",
        provider="openai_compatible", base_url="http://localhost:1234/v1",
        model="judge-v2", api_key_env=None,
    )
    observed = {}

    class Result:
        data = {"scores": [{
            "finding_id": "finding-1",
            "clarity": 4,
            "evidence_reference_quality": 5,
            "actionability": 4,
            "conciseness": 3,
            "explanation_quality": 4,
            "rationale": "The explanation is understandable and actionable.",
        }]}
        raw_text = '{"scores": []}'
        latency_ms = 10
        usage = {"input_tokens": 30, "output_tokens": 10}
        response_fingerprint = None

    def fake_invoke(model, **kwargs):
        observed.update(kwargs)
        return Result()

    monkeypatch.setattr(judge_module, "invoke_json_model", fake_invoke)
    result = judge_case(case, [{
        "finding_id": "finding-1",
        "title": "Potential SQL injection",
        "evidence": "query = f\"SELECT {user_id}\"",
        "description": "The SQL query includes user-controlled input.",
        "suggested_fix": "Use a parameterized query.",
    }], profile)

    assert result["mean_explanation_quality"] == 4.0
    assert "expected_findings" not in observed["user_payload"]
    assert "ground-truth" in observed["system_prompt"].lower()
    assert observed["temperature"] == 0


def test_judge_skips_empty_review_output():
    case = next(item for item in load_dataset(DATASET) if item.case_id == "DEV-SAFE-001")
    profile = ModelProfile(
        id="judge", display_name="Judge", provider="openai_compatible",
        base_url="http://localhost:1234/v1", model="judge-v2", api_key_env=None,
    )
    result = judge_case(case, [], profile)
    assert result["scores"] == []
    assert result["mean_explanation_quality"] is None
