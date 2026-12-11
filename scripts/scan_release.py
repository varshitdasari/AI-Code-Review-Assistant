#!/usr/bin/env python3
"""Fail closed when a release ZIP contains forbidden files or likely secrets.

This scanner intentionally examines ZIP contents, not the local working tree.
A developer may keep .env and private keys locally; the packager excludes them.
"""
from __future__ import annotations

import argparse
import re
import sys
import zipfile
from pathlib import PurePosixPath

FORBIDDEN_DIRS = {
    ".git",
    "secrets",
    "node_modules",
    "dist",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    "venv",
    "coverage",
}
FORBIDDEN_BASENAMES = {"models.json", ".env"}
FORBIDDEN_SUFFIXES = {".pem", ".pyc", ".pyo"}
TEXT_SUFFIXES = {
    ".py", ".md", ".txt", ".json", ".jsonl", ".yaml", ".yml", ".toml",
    ".ini", ".cfg", ".conf", ".env", ".ps1", ".sh", ".sql", ".ts",
    ".tsx", ".js", ".jsx", ".css", ".html", ".xml", ".properties",
}

# Exact fake values used by the benchmark/test fixtures. They are deliberately
# non-functional and are kept so the secret-detection tests remain reproducible.
ALLOWED_SYNTHETIC_VALUES = {
    "sk-test000000000000000000000000",
    "sk-1234567890abcdefghijklmnop",
    "DEMO_NOT_A_REAL_KEY_123456",
    "sk_live_1234567890abcdef123456",
    "example-not-a-real-secret-value",
    "local-database-password-123",
    "demo-oauth-client-secret-987",
}
PLACEHOLDER_PREFIXES = (
    "REPLACE_", "YOUR_", "PASTE_", "CHANGE_ME", "CHANGEME", "<", "${",
    "example", "placeholder", "YOUR-", "PASTE-",
)

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private-key-block", re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("github-fine-grained-token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}\b")),
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b")),
    ("stripe-live-secret", re.compile(r"\bsk_live_[A-Za-z0-9]{20,}\b")),
    ("openai-style-secret", re.compile(r"\bsk-(?!test\b)[A-Za-z0-9]{32,}\b")),
)
ASSIGNMENT_SECRET = re.compile(
    r"(?m)^\s*([A-Z0-9_]*(?:SECRET|PASSWORD|ACCESS_TOKEN|API_KEY|PRIVATE_KEY|CLIENT_SECRET)"
    r"[A-Z0-9_]*)\s*[:=]\s*[\"']?([^\s\"'#,]+)"
)


def _forbidden_path(name: str) -> str | None:
    normalized = name.replace("\\", "/")
    path = PurePosixPath(normalized)
    if path.is_absolute() or ".." in path.parts:
        return "unsafe archive path"
    for part in path.parts:
        if part.lower() in FORBIDDEN_DIRS:
            return f"forbidden directory: {part}"
    basename = path.name
    lower = basename.lower()
    if lower in FORBIDDEN_BASENAMES:
        return f"forbidden file: {basename}"
    if lower.startswith(".env.") and lower != ".env.example":
        return f"private environment file: {basename}"
    if path.suffix.lower() in FORBIDDEN_SUFFIXES:
        return f"forbidden file extension: {path.suffix}"
    return None


def _secret_hits(data: bytes) -> list[tuple[str, int]]:
    try:
        content = data.decode("utf-8")
    except UnicodeDecodeError:
        return []

    hits: list[tuple[str, int]] = []
    lines = content.splitlines()
    for line_number, line in enumerate(lines, start=1):
        for label, pattern in SECRET_PATTERNS:
            matched = pattern.search(line)
            if matched and matched.group(0) not in ALLOWED_SYNTHETIC_VALUES:
                hits.append((label, line_number))
        for match in ASSIGNMENT_SECRET.finditer(line):
            variable_name = match.group(1).upper()
            value = match.group(2).strip()
            if variable_name.endswith(("_PATH", "_FILE")):
                continue
            if value in ALLOWED_SYNTHETIC_VALUES:
                continue
            if value.upper().startswith(PLACEHOLDER_PREFIXES):
                continue
            if len(value) >= 20:
                hits.append(("credential-assignment", line_number))
    return hits


def scan_zip(archive_path: str) -> list[str]:
    errors: list[str] = []
    try:
        with zipfile.ZipFile(archive_path, "r") as archive:
            corrupt = archive.testzip()
            if corrupt:
                errors.append(f"ZIP CRC check failed for: {corrupt}")
            for info in archive.infolist():
                if info.is_dir():
                    continue
                problem = _forbidden_path(info.filename)
                if problem:
                    errors.append(f"{info.filename}: {problem}")
                    continue
                suffix = PurePosixPath(info.filename).suffix.lower()
                if suffix not in TEXT_SUFFIXES and PurePosixPath(info.filename).name != ".env.example":
                    continue
                for label, line_number in _secret_hits(archive.read(info)):
                    errors.append(f"{info.filename}:{line_number}: possible {label}")
    except (OSError, zipfile.BadZipFile) as exc:
        errors.append(f"Could not read ZIP: {exc}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", help="release ZIP to inspect")
    args = parser.parse_args()
    errors = scan_zip(args.archive)
    if errors:
        print("RELEASE SCAN FAILED", file=sys.stderr)
        for error in errors:
            print(f" - {error}", file=sys.stderr)
        return 1
    print(f"RELEASE SCAN PASSED: {args.archive}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
