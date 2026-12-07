import json

from benchmarks.model_clients import invoke_json_model, parse_json_object
from benchmarks.schemas import ModelProfile, ModelConfiguration


def test_parse_json_object_accepts_markdown_fence():
    assert parse_json_object('```json\n{"findings": []}\n```') == {"findings": []}


def test_openai_compatible_request_uses_temperature_zero_and_model_name(monkeypatch):
    profile = ModelProfile(
        id="test-openai",
        display_name="Test OpenAI",
        provider="openai_compatible",
        base_url="https://example.test/v1",
        model="test-model",
        api_key_env="TEST_MODEL_KEY",
    )
    monkeypatch.setenv("TEST_MODEL_KEY", "not-a-real-key")
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [{"message": {"content": '{"findings": []}'}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            }

    def fake_post(url, headers, json, timeout):
        captured.update(url=url, headers=headers, body=json, timeout=timeout)
        return FakeResponse()

    monkeypatch.setattr("benchmarks.model_clients.httpx.post", fake_post)
    result = invoke_json_model(
        profile, system_prompt="Return JSON", user_payload={"x": 1}, temperature=0
    )
    assert captured["url"] == "https://example.test/v1/chat/completions"
    assert captured["body"]["temperature"] == 0
    assert captured["body"]["max_completion_tokens"] == 5000
    assert "max_tokens" not in captured["body"]
    assert captured["body"]["model"] == "test-model"
    assert result.data == {"findings": []}
    assert result.usage["input_tokens"] == 10


def test_anthropic_request_uses_messages_api_headers(monkeypatch):
    profile = ModelProfile(
        id="test-claude",
        display_name="Test Claude",
        provider="anthropic",
        base_url="https://api.anthropic.com/v1",
        model="test-claude-model",
        api_key_env="ANTHROPIC_TEST_KEY",
        send_temperature_parameter=False,
    )
    monkeypatch.setenv("ANTHROPIC_TEST_KEY", "not-a-real-key")
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "content": [{"type": "text", "text": '{"scores": []}'}],
                "usage": {"input_tokens": 12, "output_tokens": 8},
            }

    def fake_post(url, headers, json, timeout):
        captured.update(url=url, headers=headers, body=json)
        return FakeResponse()

    monkeypatch.setattr("benchmarks.model_clients.httpx.post", fake_post)
    result = invoke_json_model(
        profile, system_prompt="Return JSON", user_payload={"x": 1}, temperature=0
    )
    assert captured["url"] == "https://api.anthropic.com/v1/messages"
    assert captured["headers"]["anthropic-version"] == "2023-06-01"
    assert "temperature" not in captured["body"]
    assert captured["body"]["max_tokens"] == 5000
    assert result.data == {"scores": []}


def test_model_config_rejects_same_model_as_candidate_and_judge():
    same = {
        "id": "candidate", "display_name": "Candidate", "provider": "openai_compatible",
        "base_url": "https://example.test/v1", "model": "same-model", "enabled": True,
    }
    judge = {
        "id": "judge", "display_name": "Judge", "provider": "openai_compatible",
        "base_url": "https://example.test/v1", "model": "same-model", "enabled": True,
    }
    try:
        ModelConfiguration.model_validate({
            "config_version": "1", "models": [same], "judge": judge,
        })
    except Exception as exc:
        assert "Judge model must differ" in str(exc)
    else:
        raise AssertionError("Expected independent judge validation to fail")


def test_model_profile_rejects_credentials_embedded_in_base_url():
    try:
        ModelProfile(
            id="unsafe-url", display_name="Unsafe URL", provider="openai_compatible",
            base_url="https://user:password@example.test/v1", model="model-v1",
            api_key_env=None,
        )
    except Exception as exc:
        assert "must not embed credentials" in str(exc)
    else:
        raise AssertionError("Expected URL credential validation to fail")
