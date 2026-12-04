"""Convert accepted findings into safe GitHub inline review comment bodies."""
from __future__ import annotations

import re

from app.schemas.review import ReviewFinding
from app.services.static_prefilter import SECRET_TOKEN_RE


MAX_SUGGESTION_CHARS = 1000


def _safe_single_line_suggestion(value: str | None) -> str | None:
    if not value:
        return None
    candidate = value.strip()
    if not candidate or len(candidate) > MAX_SUGGESTION_CHARS:
        return None
    if "\n" in candidate or "\r" in candidate or "```" in candidate:
        return None
    if SECRET_TOKEN_RE.search(candidate):
        return None
    # Reject obvious credential assignments in generated patches. A suggested
    # patch should never replace one exposed literal with another literal.
    if re.search(
        r"(?i)\b(?:api[_-]?key|secret|token|password|passwd)\b\s*[:=]\s*['\"][^'\"]{6,}['\"]",
        candidate,
    ):
        return None
    return candidate


def build_github_comment(finding: ReviewFinding) -> str:
    evidence = finding.evidence.replace("```", "'''" )[:1200]
    lines = [
        f"**{finding.severity.upper()} · {finding.title}**",
        "",
        finding.description,
        "",
        f"**Rule:** `{finding.rule_id}`  ·  **Confidence:** {finding.confidence:.0%}",
        f"**Evidence (line {finding.line_number}):**",
        f"```text\n{evidence}\n```",
    ]
    suggestion = _safe_single_line_suggestion(finding.suggested_fix)
    if suggestion:
        lines.extend([
            "",
            "**Proposed correction:**",
            "```suggestion",
            suggestion,
            "```",
            "",
            "Review this suggestion before applying it.",
        ])
    else:
        lines.extend(["", "Please review this change and update it as appropriate."])
    return "\n".join(lines)[:6000]
