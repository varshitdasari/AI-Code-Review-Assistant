"""Create a deterministic human spot-check sheet and calculate judge agreement."""
from __future__ import annotations

import argparse
import csv
import json
import random
from pathlib import Path
from typing import Any


def create_audit_sheet(scores_jsonl: Path, output_csv: Path, sample_size: int = 20, seed: int = 2026) -> int:
    if sample_size < 1:
        raise ValueError("sample_size must be at least 1")
    scores: list[dict[str, Any]] = []
    for line in scores_jsonl.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            for score in row.get("scores", []):
                scores.append({**score, "model_id": row.get("model_id", "")})
    if not scores:
        output_csv.parent.mkdir(parents=True, exist_ok=True)
        with output_csv.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["model_id", "case_id", "finding_id", "judge_score", "human_score", "human_notes"])
            writer.writeheader()
        return 0

    rng = random.Random(seed)
    selected = scores if len(scores) <= sample_size else rng.sample(scores, sample_size)
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    with output_csv.open("w", encoding="utf-8-sig", newline="") as handle:
        fields = ["model_id", "case_id", "finding_id", "judge_score", "human_score", "human_notes"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for item in selected:
            writer.writerow({
                "model_id": item.get("model_id", ""),
                "case_id": item.get("case_id", ""),
                "finding_id": item.get("finding_id", ""),
                "judge_score": item.get("explanation_quality", ""),
                "human_score": "",
                "human_notes": "",
            })
    return len(selected)


def calculate_agreement(audit_csv: Path) -> dict[str, float | int]:
    rows = []
    with audit_csv.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                judge = float(row["judge_score"])
                human = float(row["human_score"])
            except (KeyError, TypeError, ValueError):
                continue
            if not (1 <= judge <= 5 and 1 <= human <= 5):
                continue
            rows.append((judge, human))
    if not rows:
        return {"n": 0, "mae": 0.0, "within_one_point": 0.0, "exact_agreement": 0.0}
    absolute_errors = [abs(judge - human) for judge, human in rows]
    return {
        "n": len(rows),
        "mae": round(sum(absolute_errors) / len(rows), 4),
        "within_one_point": round(sum(error <= 1 for error in absolute_errors) / len(rows), 4),
        "exact_agreement": round(sum(error == 0 for error in absolute_errors) / len(rows), 4),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate LLM judge scores against human spot-checks")
    parser.add_argument("audit_csv", type=Path)
    args = parser.parse_args()
    print(json.dumps(calculate_agreement(args.audit_csv), indent=2))


if __name__ == "__main__":
    main()
