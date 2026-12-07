"""Canonical benchmark rule IDs and the small accepted prediction alias map."""
from __future__ import annotations

import re

SECURITY_RULE_IDS: tuple[str, ...] = (
    "SQL_INJECTION",
    "HARDCODED_SECRET",
    "PATH_TRAVERSAL",
    "COMMAND_INJECTION",
    "SSRF",
    "UNSAFE_DESERIALIZATION",
    "WEAK_CRYPTO",
    "EVAL_INJECTION",
    "INSECURE_RANDOM",
)

QUALITY_RULE_IDS: tuple[str, ...] = (
    "NULL_DEREFERENCE",
    "DIVISION_BY_ZERO",
    "MUTABLE_DEFAULT_ARGUMENT",
    "RESOURCE_LEAK",
    "OFF_BY_ONE",
    "SWALLOWED_EXCEPTION",
    "IDENTITY_COMPARISON",
    "INDEX_ERROR",
    "INCORRECT_ERROR_HANDLING",
    "TIMEZONE_NAIVE_COMPARISON",
    "SHARED_MUTABLE_CLASS_STATE",
    "UNBOUNDED_EXPONENTIAL_BACKOFF",
)

RULE_IDS_BY_CATEGORY: dict[str, tuple[str, ...]] = {
    "security": SECURITY_RULE_IDS,
    "quality": QUALITY_RULE_IDS,
}
ALL_RULE_IDS: frozenset[str] = frozenset(
    (*SECURITY_RULE_IDS, *QUALITY_RULE_IDS)
)

# Aliases are applied to model predictions during matching. Dataset ground truth
# must always use the canonical IDs above.
RULE_ALIASES: dict[str, str] = {
    "CWE_89": "SQL_INJECTION",
    "SQLI": "SQL_INJECTION",
    "HARDCODED_CREDENTIAL": "HARDCODED_SECRET",
    "HARDCODED_CREDENTIALS": "HARDCODED_SECRET",
    "HARDCODED_SECRETS": "HARDCODED_SECRET",
    "DIRECTORY_TRAVERSAL": "PATH_TRAVERSAL",
    "OFF_BY_ONE_ERROR": "OFF_BY_ONE",
    "UNBOUNDED_RETRY_BACKOFF": "UNBOUNDED_EXPONENTIAL_BACKOFF",
    "DIVIDE_BY_ZERO": "DIVISION_BY_ZERO",
}


def normalize_rule_id(value: str) -> str:
    """Normalize punctuation/case and resolve supported rule aliases."""
    normalized = re.sub(r"[^A-Z0-9]+", "_", value.upper()).strip("_")
    return RULE_ALIASES.get(normalized, normalized)
