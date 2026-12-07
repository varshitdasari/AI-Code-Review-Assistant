from benchmarks.prompts import REVIEW_PROMPT_VERSION, review_system_prompt
from benchmarks.rules import RULE_IDS_BY_CATEGORY


def test_review_prompt_contains_every_canonical_rule_id_by_category():
    assert REVIEW_PROMPT_VERSION == "phase4-review-v2"
    for pass_name in ("security", "quality"):
        prompt = review_system_prompt(pass_name)
        assert "Security:" in prompt
        assert "Quality:" in prompt
        assert "use exactly" in prompt.lower()
        for rule_ids in RULE_IDS_BY_CATEGORY.values():
            for rule_id in rule_ids:
                assert rule_id in prompt
