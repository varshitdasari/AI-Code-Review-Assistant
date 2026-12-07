"""Provider-neutral JSON model client used only by the Phase 4 benchmark.

Supports OpenAI-compatible chat-completions endpoints (OpenAI, Ollama, vLLM,
LM Studio and similar services) and the Anthropic Messages API.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from typing import Any

import httpx

from benchmarks.schemas import ModelProfile


@dataclass
class ModelCallResult:
    data: dict[str, Any]
    raw_text: str
    latency_ms: int
    usage: dict[str, int]
    response_fingerprint: str | None = None


def _clean_json_text(value: str) -> str:
    cleaned = value.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def parse_json_object(value: str) -> dict[str, Any]:
    cleaned = _clean_json_text(value)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("Model response did not contain a JSON object")
        parsed = json.loads(cleaned[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("Model response JSON root must be an object")
    return parsed


def _extract_openai_content(payload: dict[str, Any]) -> tuple[str, dict[str, int], str | None]:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise RuntimeError("Model response has no choices")
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, list):
        content = "\n".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Model response contains no text content")
    usage_raw = payload.get("usage") or {}
    usage = {
        "input_tokens": int(usage_raw.get("prompt_tokens") or 0),
        "output_tokens": int(usage_raw.get("completion_tokens") or 0),
    }
    return content, usage, payload.get("system_fingerprint")


def _extract_anthropic_content(payload: dict[str, Any]) -> tuple[str, dict[str, int], str | None]:
    blocks = payload.get("content") or []
    text_parts = [block.get("text", "") for block in blocks if block.get("type") == "text"]
    content = "\n".join(part for part in text_parts if part)
    if not content.strip():
        raise RuntimeError("Anthropic response contains no text content")
    usage_raw = payload.get("usage") or {}
    usage = {
        "input_tokens": int(usage_raw.get("input_tokens") or 0),
        "output_tokens": int(usage_raw.get("output_tokens") or 0),
    }
    return content, usage, None


def invoke_json_model(
    profile: ModelProfile,
    *,
    system_prompt: str,
    user_payload: dict[str, Any],
    temperature: float = 0.0,
) -> ModelCallResult:
    """Invoke a model and parse one JSON object. Secrets are read only from env."""
    if temperature != 0:
        raise ValueError("Phase 4 evaluation fixes temperature at 0 for reproducibility")

    api_key = os.getenv(profile.api_key_env, "") if profile.api_key_env else ""
    if profile.api_key_env and not api_key:
        raise RuntimeError(
            f"Environment variable {profile.api_key_env} is required for model {profile.id}"
        )

    headers = {"Content-Type": "application/json"}
    base_url = profile.base_url.rstrip("/")
    body = json.dumps(user_payload, ensure_ascii=False)

    if profile.provider == "anthropic":
        url = base_url if base_url.endswith("/messages") else f"{base_url}/messages"
        headers.update({
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        })
        request_body = {
            "model": profile.model,
            "system": system_prompt,
            "messages": [{"role": "user", "content": body}],
            "max_tokens": profile.max_output_tokens,
        }
        if profile.send_temperature_parameter:
            request_body["temperature"] = 0
    else:
        url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        request_body = {
            "model": profile.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": body},
            ],
            profile.max_tokens_parameter: profile.max_output_tokens,
        }
        if profile.send_temperature_parameter:
            request_body["temperature"] = 0
        if profile.json_mode:
            request_body["response_format"] = {"type": "json_object"}

    started = time.perf_counter()
    try:
        response = httpx.post(
            url,
            headers=headers,
            json=request_body,
            timeout=profile.timeout_seconds,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        # Never log the HTTP response body: provider errors can echo submitted source.
        raise RuntimeError(
            f"Model {profile.id} request failed with HTTP {exc.response.status_code}"
        ) from exc
    except httpx.TimeoutException as exc:
        raise RuntimeError(f"Model {profile.id} request timed out") from exc
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Could not reach model endpoint for {profile.id}") from exc

    latency_ms = int((time.perf_counter() - started) * 1000)
    response_payload = response.json()
    if profile.provider == "anthropic":
        raw_text, usage, fingerprint = _extract_anthropic_content(response_payload)
    else:
        raw_text, usage, fingerprint = _extract_openai_content(response_payload)
    return ModelCallResult(
        data=parse_json_object(raw_text),
        raw_text=raw_text,
        latency_ms=latency_ms,
        usage=usage,
        response_fingerprint=fingerprint,
    )
