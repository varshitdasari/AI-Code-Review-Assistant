from pathlib import Path

from benchmarks.dataset_loader import load_dataset
from benchmarks.review_adapter import run_review_case
from benchmarks.schemas import ModelProfile


ROOT = Path(__file__).resolve().parents[3]
DATASET = ROOT / "datasets" / "phase4" / "code_review_benchmark_v1.jsonl"


def test_review_adapter_uses_static_findings_when_model_passes_return_no_findings(monkeypatch):
    import benchmarks.review_adapter as adapter

    case = next(item for item in load_dataset(DATASET) if item.case_id == "DEV-SEC-001")
    profile = ModelProfile(
        id="fake-model", display_name="Fake", provider="openai_compatible",
        base_url="http://localhost:1234/v1", model="fake", api_key_env=None,
    )
    calls = []

    class Result:
        def __init__(self):
            self.data = {"findings": []}
            self.raw_text = '{"findings": []}'
            self.latency_ms = 1
            self.usage = {"input_tokens": 1, "output_tokens": 1}
            self.response_fingerprint = None

    def fake_invoke(model, **kwargs):
        calls.append(kwargs["system_prompt"])
        return Result()

    monkeypatch.setattr(adapter, "invoke_json_model", fake_invoke)
    result = run_review_case(
        case, profile, critic_enabled=False, rag_enabled=False, min_confidence=0.65
    )
    assert len(calls) == 2
    assert result["status"] == "completed"
    assert any(item["rule_id"] == "SQL_INJECTION" for item in result["predicted_findings"])


def test_review_adapter_applies_critic_separately_from_evidence_gate(monkeypatch):
    import benchmarks.review_adapter as adapter

    case = next(item for item in load_dataset(DATASET) if item.case_id == "DEV-SEC-001")
    profile = ModelProfile(
        id="fake-model", display_name="Fake", provider="openai_compatible",
        base_url="http://localhost:1234/v1", model="fake", api_key_env=None,
    )

    class Result:
        def __init__(self, data):
            self.data = data
            self.raw_text = str(data)
            self.latency_ms = 1
            self.usage = {"input_tokens": 1, "output_tokens": 1}
            self.response_fingerprint = None

    def fake_invoke(model, **kwargs):
        payload = kwargs["user_payload"]
        if "candidate_findings" in payload:
            candidate = payload["candidate_findings"][0]
            return Result({"decisions": [{"finding_id": candidate["finding_id"], "keep": False, "reason": "Rejected in test"}]})
        return Result({"findings": []})

    monkeypatch.setattr(adapter, "invoke_json_model", fake_invoke)
    result = run_review_case(
        case, profile, critic_enabled=True, rag_enabled=False, min_confidence=0.65
    )
    assert result["status"] == "completed"
    assert result["predicted_findings"] == []
    assert any(item["stage"] == "critic" for item in result["raw_outputs"])


def test_rag_ablation_switches_only_the_supplied_context(monkeypatch):
    import benchmarks.review_adapter as adapter

    case = next(item for item in load_dataset(DATASET) if item.case_id == "DEV-SAFE-003")
    profile = ModelProfile(
        id="fake-model", display_name="Fake", provider="openai_compatible",
        base_url="http://localhost:1234/v1", model="fake", api_key_env=None,
    )
    captured = []

    class Result:
        data = {"findings": []}
        raw_text = '{"findings": []}'
        latency_ms = 1
        usage = {"input_tokens": 1, "output_tokens": 1}
        response_fingerprint = None

    def fake_invoke(model, **kwargs):
        captured.append(kwargs["user_payload"]["related_repository_context"])
        return Result()

    monkeypatch.setattr(adapter, "invoke_json_model", fake_invoke)
    run_review_case(case, profile, critic_enabled=False, rag_enabled=True)
    run_review_case(case, profile, critic_enabled=False, rag_enabled=False)
    # Each run invokes two review passes (security then quality). The first
    # two captures therefore belong to the RAG-on run, and the next two to
    # the RAG-off run.
    assert len(captured) == 4
    assert captured[0] and captured[1]
    assert captured[2] == [] and captured[3] == []


def test_rag_context_is_redacted_before_external_model_call(monkeypatch):
    import benchmarks.review_adapter as adapter
    from benchmarks.schemas import RagContextItem

    case = next(item for item in load_dataset(DATASET) if item.case_id == "DEV-SAFE-003")
    case = case.model_copy(update={
        "rag_context": [RagContextItem(
            path="app/config.py",
            relationship="related",
            content='API_KEY = "sk-1234567890abcdefghijklmnop"',
        )]
    })
    profile = ModelProfile(
        id="fake-model", display_name="Fake", provider="openai_compatible",
        base_url="http://localhost:1234/v1", model="fake", api_key_env=None,
    )
    captured = []

    class Result:
        data = {"findings": []}
        raw_text = '{"findings": []}'
        latency_ms = 1
        usage = {"input_tokens": 1, "output_tokens": 1}
        response_fingerprint = None

    def fake_invoke(model, **kwargs):
        captured.append(kwargs["user_payload"]["related_repository_context"][0]["content"])
        return Result()

    monkeypatch.setattr(adapter, "invoke_json_model", fake_invoke)
    run_review_case(case, profile, critic_enabled=False, rag_enabled=True)
    assert captured
    assert all("sk-1234567890" not in content for content in captured)
    assert all("[REDACTED_SECRET]" in content for content in captured)
