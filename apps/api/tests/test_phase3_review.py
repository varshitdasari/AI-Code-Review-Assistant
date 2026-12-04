import json

from app.config import settings
from app.schemas.review import ReviewFinding
from app.services.critic_service import (
    filter_false_positives,
    has_valid_added_line_evidence,
)
from app.services.review_llm_client import run_review_pass
from app.services.static_prefilter import (
    ReviewFileContext,
    redact_line,
    run_static_prefilter,
)
from app.services.suggestion_service import build_github_comment


def test_static_prefilter_detects_dynamic_sql_construction():
    source = '''def get_user(request, cursor):
    user_id = request.args.get("id")
    query = f"SELECT * FROM users WHERE id = {user_id}"
    cursor.execute(query)
    return cursor.fetchone()
'''
    findings = run_static_prefilter("app/users.py", source, {3, 4})
    assert any(item.rule_id == "SQL_INJECTION" for item in findings)
    assert all(item.line_number in {3, 4} for item in findings)


def test_static_prefilter_detects_and_redacts_hardcoded_secret():
    secret_line = 'PAYMENT_API_KEY = "sk_live_1234567890abcdef123456"'
    findings = run_static_prefilter("app/settings.py", secret_line, {1})
    secret_findings = [item for item in findings if item.rule_id == "HARDCODED_SECRET"]
    assert len(secret_findings) == 1
    assert "1234567890abcdef" not in secret_findings[0].evidence
    assert "[REDACTED_SECRET]" in secret_findings[0].evidence
    assert "1234567890abcdef" not in redact_line(secret_line)


def test_static_prefilter_detects_request_controlled_path_traversal():
    source = '''def download(request):
    filename = request.args.get("file")
    target = os.path.join(UPLOAD_DIR, filename)
    return send_file(target)
'''
    findings = run_static_prefilter("app/downloads.py", source, {3, 4})
    path_findings = [item for item in findings if item.rule_id == "PATH_TRAVERSAL"]
    assert len(path_findings) == 1
    assert path_findings[0].line_number == 3


def test_evidence_gate_rejects_non_added_or_mismatched_line():
    source = "def handler():\n    value = 1\n    cursor.execute(value)\n"
    context = ReviewFileContext(
        path="app/db.py",
        language="python",
        source=source,
        added_line_numbers=frozenset({3}),
    )
    good = ReviewFinding(
        finding_id="good",
        category="security",
        rule_id="SQL_INJECTION",
        title="Potential SQL injection",
        severity="high",
        confidence=0.9,
        file_path="app/db.py",
        line_number=3,
        evidence="cursor.execute(value)",
        description="A dynamically built query is executed.",
        suggested_fix=None,
        origin="static",
    )
    bad_line = good.model_copy(update={"line_number": 2, "evidence": "value = 1"})
    bad_quote = good.model_copy(update={"evidence": "different_source_code()"})

    assert has_valid_added_line_evidence(good, {"app/db.py": context})[0] is True
    assert has_valid_added_line_evidence(bad_line, {"app/db.py": context})[0] is False
    assert has_valid_added_line_evidence(bad_quote, {"app/db.py": context})[0] is False


def test_critic_filters_false_evidence_and_keeps_grounded_static_finding(monkeypatch):
    monkeypatch.setattr(settings, "review_min_confidence", 0.65)
    context = ReviewFileContext(
        path="app/db.py",
        language="python",
        source="cursor.execute(query)\n",
        added_line_numbers=frozenset({1}),
    )
    valid = ReviewFinding(
        finding_id="valid",
        category="security",
        rule_id="SQL_INJECTION",
        title="Potential SQL injection",
        severity="high",
        confidence=0.9,
        file_path="app/db.py",
        line_number=1,
        evidence="cursor.execute(query)",
        description="The query variable contains interpolated user data.",
        suggested_fix=None,
        origin="static",
    )
    invalid = valid.model_copy(update={"finding_id": "invalid", "line_number": 2})
    result = filter_false_positives(
        [valid, invalid], {"app/db.py": context}, use_llm_critic=False
    )
    assert [item.finding_id for item in result] == ["valid"]


def test_github_comment_contains_suggestion_block_only_for_single_line_fix():
    finding = ReviewFinding(
        finding_id="fix-me",
        category="security",
        rule_id="SQL_INJECTION",
        title="Potential SQL injection",
        severity="high",
        confidence=0.95,
        file_path="app/db.py",
        line_number=12,
        evidence="cursor.execute(query)",
        description="Bind query values instead of interpolating them.",
        suggested_fix="cursor.execute(sql, (user_id,))",
        origin="security_llm",
    )
    comment = build_github_comment(finding)
    assert "```suggestion" in comment
    assert "cursor.execute(sql, (user_id,))" in comment

    unsafe = finding.model_copy(update={"suggested_fix": "line_one\nline_two"})
    assert "```suggestion" not in build_github_comment(unsafe)


def test_responses_api_structured_output_is_validated_by_pydantic(monkeypatch):
    output = {
        "findings": [
            {
                "finding_id": "model-finding-1",
                "category": "security",
                "rule_id": "SQL_INJECTION",
                "title": "Potential SQL injection",
                "severity": "high",
                "confidence": 0.94,
                "file_path": "app/db.py",
                "line_number": 8,
                "evidence": "cursor.execute(query)",
                "description": "The SQL query is built using interpolated user input.",
                "suggested_fix": "cursor.execute(sql, (user_id,))",
            }
        ]
    }

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "output": [{
                    "type": "message",
                    "content": [{"type": "output_text", "text": json.dumps(output)}],
                }]
            }

    def fake_post(*args, **kwargs):
        assert args[0].endswith("/responses")
        assert kwargs["json"]["text"]["format"]["type"] == "json_schema"
        assert kwargs["json"]["text"]["format"]["strict"] is True
        return FakeResponse()

    monkeypatch.setattr(settings, "review_llm_provider", "openai")
    monkeypatch.setattr(settings, "review_llm_base_url", "https://api.openai.com/v1")
    monkeypatch.setattr(settings, "openai_api_key", "unit-test-key")
    monkeypatch.setattr("app.services.review_llm_client.httpx.post", fake_post)

    result = run_review_pass("security", {"files": []})
    assert len(result.findings) == 1
    assert result.findings[0].line_number == 8


def test_path_prefilter_does_not_flag_recognized_safe_join_wrapper():
    source = '''def download(request):
    filename = request.args.get("file")
    target = safe_join(UPLOAD_DIR, filename)
    return send_file(target)
'''
    findings = run_static_prefilter("app/downloads.py", source, {3, 4})
    assert not any(item.rule_id == "PATH_TRAVERSAL" for item in findings)


def test_model_critic_can_reject_a_grounded_false_positive(monkeypatch):
    from app.schemas.review import CriticDecision, CriticPassOutput
    import app.services.critic_service as critic_module

    monkeypatch.setattr(settings, "review_llm_provider", "openai")
    context = ReviewFileContext(
        path="app/db.py",
        language="python",
        source="cursor.execute(query)\n",
        added_line_numbers=frozenset({1}),
    )
    candidate = ReviewFinding(
        finding_id="candidate-1",
        category="security",
        rule_id="SQL_INJECTION",
        title="Potential SQL injection",
        severity="high",
        confidence=0.9,
        file_path="app/db.py",
        line_number=1,
        evidence="cursor.execute(query)",
        description="A candidate finding for critic testing.",
        suggested_fix=None,
        origin="security_llm",
    )

    def reject_candidate(payload):
        assert "source_context" in payload[0]
        return CriticPassOutput(decisions=[CriticDecision(
            finding_id="candidate-1",
            keep=False,
            reason="The surrounding code uses a parameterized query.",
        )])

    monkeypatch.setattr(critic_module, "run_critic_pass", reject_candidate)
    result = filter_false_positives(
        [candidate], {"app/db.py": context}, use_llm_critic=True
    )
    assert result == []


def test_github_pull_files_request_uses_pagination(monkeypatch):
    import app.integrations.github.client as github_client

    requested_pages = []

    class FakeResponse:
        def __init__(self, rows):
            self.rows = rows

        def raise_for_status(self):
            return None

        def json(self):
            return self.rows

    def fake_get(url, headers, params, timeout):
        requested_pages.append(params["page"])
        if params["page"] == 1:
            return FakeResponse([{"filename": f"file-{index}.py"} for index in range(100)])
        return FakeResponse([{"filename": "last-file.py"}])

    monkeypatch.setattr(github_client.httpx, "get", fake_get)
    result = github_client.get_pull_files("token", "owner/repo", 12)
    assert len(result) == 101
    assert requested_pages == [1, 2]


def test_seeded_fixture_files_cover_all_three_security_rules():
    from pathlib import Path

    fixture_dir = Path(__file__).parent / "fixtures" / "phase3"
    expected = {
        "sql_injection.py": "SQL_INJECTION",
        "hardcoded_secret.py": "HARDCODED_SECRET",
        "path_traversal.py": "PATH_TRAVERSAL",
    }
    for filename, expected_rule in expected.items():
        fixture_path = fixture_dir / filename
        source = fixture_path.read_text(encoding="utf-8")
        added_lines = range(1, len(source.splitlines()) + 1)
        findings = run_static_prefilter(filename, source, added_lines)
        assert expected_rule in {finding.rule_id for finding in findings}


def test_static_prefilter_does_not_flag_constant_only_sql_interpolation():
    source = '''query = f"SELECT * FROM users WHERE id = {1}"
connection.execute(query)
'''
    findings = run_static_prefilter("app/users.py", source, {1, 2})
    assert not any(item.rule_id == "SQL_INJECTION" for item in findings)


def test_path_prefilter_reports_added_path_join_when_existing_sink_consumes_it():
    source = '''filename = request.args.get("file")
target = os.path.join(UPLOAD_DIR, filename)
return send_file(target)
'''
    findings = run_static_prefilter("app/downloads.py", source, {2})
    path_findings = [item for item in findings if item.rule_id == "PATH_TRAVERSAL"]
    assert len(path_findings) == 1
    assert path_findings[0].line_number == 2


def test_pr_walkthrough_summary_validates_structured_output(monkeypatch):
    from app.services.review_llm_client import run_summary_pass

    sample_summary = {
        "purpose_summary": "Adds an OTP expiry validation helper for login verification.",
        "file_impacts": [
            {
                "file_path": "otp_utils.py",
                "what_it_does": "Checks whether a generated OTP timestamp is still within its validity window.",
                "where_it_helps": "Prevents expired one-time passwords from being accepted during user sign-in.",
            }
        ],
        "security_and_quality_verdict": "Clean implementation with proper UTC timestamp comparison and no vulnerabilities.",
    }

    class FakeChatResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(sample_summary),
                        }
                    }
                ]
            }

    def fake_post(*args, **kwargs):
        assert args[0].endswith("/chat/completions")
        assert kwargs["json"]["response_format"]["type"] == "json_schema"
        return FakeChatResponse()

    monkeypatch.setattr(settings, "review_llm_provider", "openai")
    monkeypatch.setattr(settings, "review_llm_base_url", "https://generativelanguage.googleapis.com/v1beta/openai")
    monkeypatch.setattr(settings, "openai_api_key", "unit-test-key")
    monkeypatch.setattr("app.services.review_llm_client.httpx.post", fake_post)

    result = run_summary_pass({"files": [{"path": "otp_utils.py"}]})
    assert result.file_impacts[0].file_path == "otp_utils.py"
    assert "expired" in result.file_impacts[0].where_it_helps


def test_pr_walkthrough_fallback_handles_context_without_added_lines():
    from types import SimpleNamespace
    from app.services.review_service import _build_fallback_summary

    summary = _build_fallback_summary([SimpleNamespace(path="otp_expiry_helper.py")])
    assert summary.file_impacts[0].file_path == "otp_expiry_helper.py"
