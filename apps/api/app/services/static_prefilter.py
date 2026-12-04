"""Deterministic, conservative pre-filter for changed source lines.

The pre-filter creates candidates; it does not claim that every candidate is
exploitable. The critic later requires an exact match to an added source line.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Iterable

from app.schemas.review import ReviewFinding


SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(?:[a-z0-9]+_)*(?:api[_-]?key|access[_-]?key|secret(?:[_-]?key)?|token|password|passwd|credential|client[_-]?secret|private[_-]?key)"
    r"\b\s*[:=]\s*(?:[rubfRUBF]{0,2})?([\"'])([^\"'\r\n]{6,})([\"'])"
)
SECRET_TOKEN_RE = re.compile(
    r"(?i)(?:sk-[a-z0-9_-]{16,}|sk_(?:live|test)_[a-z0-9]{16,}|gh[pousr]_[a-z0-9]{20,}|github_pat_[a-z0-9_]{20,}|AKIA[0-9A-Z]{16})"
)
PLACEHOLDER_VALUES = {
    "changeme", "change_me", "replace_me", "your_api_key", "your_token",
    "example", "placeholder", "dummy", "test", "none", "null", "xxxxx",
}

SQL_KEYWORD_RE = re.compile(r"(?i)\b(?:select|insert|update|delete|replace|merge)\b")
SQL_DYNAMIC_RE = re.compile(
    r"(?is)(?:\bf[\"']|\.format\s*\(|[\"'][^\"'\r\n]*[\"']\s*%\s*[A-Za-z_(]|"
    r"[\"'][^\"'\r\n]*[\"']\s*\+\s*[A-Za-z_(]|\+\s*[A-Za-z_]\w*)"
)
SQL_EXECUTE_RE = re.compile(r"(?i)\b(?:execute|executemany|raw|rawquery|query)\s*\(")
ASSIGNMENT_RE = re.compile(r"^\s*(?:(?:const|let|var)\s+)?([A-Za-z_]\w*)\s*(?::[^=]+)?=\s*(.*)$")

USER_INPUT_RE = re.compile(
    r"(?i)(?:request\s*\.\s*(?:args|form|values|query_params|params|GET|POST|data|json)"
    r"|req\s*\.\s*(?:query|body|params)"
    r"|ctx\s*\.\s*(?:query|params)"
    r"|input\s*\()"
)
PATH_JOIN_RE = re.compile(r"(?i)(?:os\s*\.\s*path\s*\.\s*join|path\s*\.\s*join|joinpath)\s*\(")
PATH_SINK_RE = re.compile(
    r"(?i)\b(?:open|send_file|send_from_directory|FileResponse|readFile|readFileSync|"
    r"createReadStream|writeFile|writeFileSync)\s*\("
)
PATH_SANITIZER_RE = re.compile(r"(?i)\b(?:safe_join|secure_filename|is_relative_to)\s*\(")


@dataclass(frozen=True)
class ReviewFileContext:
    path: str
    language: str
    source: str
    added_line_numbers: frozenset[int]

    @property
    def lines(self) -> list[str]:
        return self.source.splitlines()


def finding_id(rule_id: str, path: str, line_number: int) -> str:
    raw = f"{rule_id}|{path}|{line_number}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def is_placeholder_secret(value: str) -> bool:
    normalized = re.sub(r"[^a-z0-9]", "", value.lower())
    return (
        normalized in {re.sub(r"[^a-z0-9]", "", item) for item in PLACEHOLDER_VALUES}
        or normalized.startswith("your")
        or normalized.startswith("replace")
    )


def redact_line(line: str) -> str:
    """Mask secret-like literals before source is sent to an external model."""
    line = SECRET_ASSIGNMENT_RE.sub(
        lambda match: match.group(0).replace(match.group(2), "[REDACTED_SECRET]"), line
    )
    line = SECRET_TOKEN_RE.sub("[REDACTED_SECRET]", line)
    return line


def redact_source(source: str) -> str:
    return "\n".join(redact_line(line) for line in source.splitlines())


def _make_finding(
    *, rule_id: str, title: str, severity: str, confidence: float,
    path: str, line_number: int, evidence: str, description: str,
) -> ReviewFinding:
    return ReviewFinding(
        finding_id=finding_id(rule_id, path, line_number),
        category="security",
        rule_id=rule_id,
        title=title,
        severity=severity,
        confidence=confidence,
        file_path=path,
        line_number=line_number,
        evidence=redact_line(evidence),
        description=description,
        suggested_fix=None,
        origin="static",
    )


def _request_controlled_variables(lines: list[str]) -> set[str]:
    """Track simple same-file assignments originating from request input."""
    tainted: set[str] = set()
    for line in lines:
        assignment = ASSIGNMENT_RE.match(line)
        if not assignment:
            continue
        name, rhs = assignment.groups()
        if USER_INPUT_RE.search(rhs) or any(
            re.search(rf"\b{re.escape(variable)}\b", rhs) for variable in tainted
        ):
            tainted.add(name)
    return tainted


def _dynamic_sql_variables(lines: list[str], tainted: set[str]) -> dict[str, int]:
    """Find SQL-building variables that incorporate request-controlled values."""
    variables: dict[str, int] = {}
    for line_number, line in enumerate(lines, start=1):
        assignment = ASSIGNMENT_RE.match(line)
        if not assignment:
            continue
        name, rhs = assignment.groups()
        has_untrusted_input = USER_INPUT_RE.search(rhs) or any(
            re.search(rf"\b{re.escape(variable)}\b", rhs) for variable in tainted
        )
        if SQL_KEYWORD_RE.search(rhs) and SQL_DYNAMIC_RE.search(rhs) and has_untrusted_input:
            variables[name] = line_number
        elif any(re.search(rf"\b{re.escape(variable)}\b", rhs) for variable in variables):
            variables[name] = line_number
    return variables


def _tainted_path_variables(lines: list[str]) -> set[str]:
    """Lightweight same-file taint propagation from request input to path joins."""
    tainted: set[str] = set()
    path_variables: set[str] = set()
    safe_variables: set[str] = set()
    for line in lines:
        assignment = ASSIGNMENT_RE.match(line)
        if not assignment:
            continue
        name, rhs = assignment.groups()
        # A recognized sanitizer breaks the simple taint chain. This is a
        # conservative heuristic, not a substitute for a full data-flow engine.
        if PATH_SANITIZER_RE.search(rhs):
            safe_variables.add(name)
            tainted.discard(name)
            path_variables.discard(name)
            continue
        active_taint = tainted - safe_variables
        rhs_is_tainted = bool(USER_INPUT_RE.search(rhs)) or any(
            re.search(rf"\b{re.escape(variable)}\b", rhs) for variable in active_taint
        )
        if rhs_is_tainted:
            tainted.add(name)
            if PATH_JOIN_RE.search(rhs) or re.search(r"(?i)\bPath\s*\([^)]*\)\s*/", rhs):
                path_variables.add(name)
        safe_variables.discard(name)
    return path_variables | (tainted - safe_variables)


def run_static_prefilter(
    path: str, source: str, added_line_numbers: Iterable[int]
) -> list[ReviewFinding]:
    """Return candidates whose evidence line is part of the PR's added lines."""
    lines = source.splitlines()
    added = set(added_line_numbers)
    if not lines or not added:
        return []

    untrusted_variables = _request_controlled_variables(lines)
    sql_variables = _dynamic_sql_variables(lines, untrusted_variables)
    path_variables = _tainted_path_variables(lines)
    results: list[ReviewFinding] = []
    seen: set[tuple[str, int]] = set()
    path_reported_variables: set[str] = set()

    for line_number in sorted(added):
        if line_number < 1 or line_number > len(lines):
            continue
        line = lines[line_number - 1]

        secret_match = SECRET_ASSIGNMENT_RE.search(line)
        token_match = SECRET_TOKEN_RE.search(line)
        if secret_match and not is_placeholder_secret(secret_match.group(2)):
            marker = ("HARDCODED_SECRET", line_number)
            if marker not in seen:
                seen.add(marker)
                results.append(_make_finding(
                    rule_id="HARDCODED_SECRET",
                    title="Possible hardcoded secret",
                    severity="high",
                    confidence=0.98,
                    path=path,
                    line_number=line_number,
                    evidence=line,
                    description=(
                        "A credential-like variable is assigned a literal value. "
                        "Move the value to a secret manager or environment configuration, "
                        "and rotate it if it was a real credential."
                    ),
                ))
        elif token_match:
            marker = ("HARDCODED_SECRET", line_number)
            if marker not in seen:
                seen.add(marker)
                results.append(_make_finding(
                    rule_id="HARDCODED_SECRET",
                    title="Possible hardcoded secret token",
                    severity="critical",
                    confidence=0.99,
                    path=path,
                    line_number=line_number,
                    evidence=line,
                    description=(
                        "A token-shaped credential appears directly in source code. "
                        "Remove it from source control and rotate it if it is genuine."
                    ),
                ))

        dynamic_sql_has_untrusted_input = bool(
            USER_INPUT_RE.search(line) or any(
                re.search(rf"\b{re.escape(name)}\b", line) for name in untrusted_variables
            )
        )
        has_dynamic_sql = bool(
            SQL_KEYWORD_RE.search(line)
            and SQL_DYNAMIC_RE.search(line)
            and dynamic_sql_has_untrusted_input
        )
        execute_call = SQL_EXECUTE_RE.search(line)
        variables_used_by_execute = [
            name for name in sql_variables
            if re.search(rf"\b{re.escape(name)}\b", line)
        ]
        # If the unsafe SQL construction itself is added, report that line once.
        # Report the execute line only when the construction predates this diff.
        execute_uses_dynamic_var = bool(
            execute_call and any(sql_variables[name] not in added for name in variables_used_by_execute)
        )
        direct_unsafe_execute = bool(
            execute_call and SQL_KEYWORD_RE.search(line) and SQL_DYNAMIC_RE.search(line)
        )
        if has_dynamic_sql or execute_uses_dynamic_var or direct_unsafe_execute:
            marker = ("SQL_INJECTION", line_number)
            if marker not in seen:
                seen.add(marker)
                results.append(_make_finding(
                    rule_id="SQL_INJECTION",
                    title="Potential SQL injection",
                    severity="high",
                    confidence=0.90,
                    path=path,
                    line_number=line_number,
                    evidence=line,
                    description=(
                        "SQL statement text appears to include dynamically interpolated or "
                        "concatenated values. Use parameterized queries and pass values "
                        "separately from the SQL statement."
                    ),
                ))

        path_assignment = ASSIGNMENT_RE.match(line)
        path_variable_built_here = None
        if path_assignment:
            assigned_name, rhs = path_assignment.groups()
            is_path_join = PATH_JOIN_RE.search(rhs) or re.search(
                r"(?i)\bPath\s*\([^)]*\)\s*/", rhs
            )
            if assigned_name in path_variables and is_path_join and not PATH_SANITIZER_RE.search(rhs):
                # Report the newly added unsafe path construction when a later
                # file-system sink consumes the variable, even if that sink line
                # was not changed in this PR.
                if any(
                    PATH_SINK_RE.search(other_line)
                    and re.search(rf"\b{re.escape(assigned_name)}\b", other_line)
                    for other_line in lines
                ):
                    path_variable_built_here = assigned_name

        if path_variable_built_here:
            marker = ("PATH_TRAVERSAL", line_number)
            if marker not in seen:
                seen.add(marker)
                path_reported_variables.add(path_variable_built_here)
                results.append(_make_finding(
                    rule_id="PATH_TRAVERSAL",
                    title="Potential path traversal",
                    severity="high",
                    confidence=0.90,
                    path=path,
                    line_number=line_number,
                    evidence=line,
                    description=(
                        "A path derived from request input is joined to a base directory "
                        "and later passed to a file-system operation without a recognized "
                        "containment check. Resolve the path and verify that it remains "
                        "inside the allowed base directory."
                    ),
                ))

        if PATH_SINK_RE.search(line):
            used_path_variables = [
                name for name in path_variables
                if re.search(rf"\b{re.escape(name)}\b", line)
            ]
            uses_tainted = bool(USER_INPUT_RE.search(line)) or bool(used_path_variables)
            sanitized = bool(PATH_SANITIZER_RE.search(line))
            if uses_tainted and not sanitized and not any(
                name in path_reported_variables for name in used_path_variables
            ):
                marker = ("PATH_TRAVERSAL", line_number)
                if marker not in seen:
                    seen.add(marker)
                    results.append(_make_finding(
                        rule_id="PATH_TRAVERSAL",
                        title="Potential path traversal",
                        severity="high",
                        confidence=0.86,
                        path=path,
                        line_number=line_number,
                        evidence=line,
                        description=(
                            "A file-system operation receives a path derived from request "
                            "input. Resolve the path against an allowed base directory and "
                            "verify that the resolved path remains inside that directory."
                        ),
                    ))

    return results
