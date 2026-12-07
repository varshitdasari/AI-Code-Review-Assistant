"""Write deterministic, machine-readable and human-readable benchmark reports."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    if fieldnames is None:
        preferred = [
            "model_id", "display_name", "provider", "model", "variant",
            "critic_enabled", "rag_enabled", "case_count", "tp", "fp", "fn",
            "precision", "recall", "f1", "f1_ci_95_low", "f1_ci_95_high",
            "bootstrap_resamples", "bootstrap_seed",
        ]
        present = {key for row in rows for key in row}
        fieldnames = [key for key in preferred if key in present]
        fieldnames += [key for row in rows for key in row if key not in fieldnames]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({
                key: json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value
                for key, value in row.items()
            })


def _ci_label(row: dict[str, Any]) -> str:
    low = row.get("f1_ci_95_low")
    high = row.get("f1_ci_95_high")
    if low is None or high is None:
        return "n/a"
    return f"[{float(low):.3f}, {float(high):.3f}]"


def write_markdown_report(
    path: Path,
    *,
    run_id: str,
    split: str,
    model_rows: list[dict[str, Any]],
    ablation_rows: list[dict[str, Any]],
    judge_mean: float | None,
    judge_model_name: str | None,
) -> None:
    lines = [
        f"# Phase 4 Benchmark Report — {run_id}",
        "",
        f"- **Split:** `{split}`",
        "- **Primary metric:** strict ground-truth F1 (same category/rule, file, and line within tolerance)",
        "- **LLM judge:** secondary explanation-quality measurement only",
        "- **F1 uncertainty:** seeded 95% percentile bootstrap confidence interval over cases (1,000 resamples; seed 42)",
        "",
        "## Model comparison (primary pipeline: critic ON, RAG context ON)",
        "",
        "| Model | Provider | Cases | TP | FP | FN | Precision | Recall | F1 | F1 95% CI | File localization | Line localization | Judge quality /5 | Est. cost (USD) | Failure rate | Mean latency (ms) | Input tokens | Output tokens |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in model_rows:
        lines.append(
            "| {model} | {provider} | {case_count} | {tp} | {fp} | {fn} | "
            "{precision:.3f} | {recall:.3f} | {f1:.3f} | {f1_ci} | "
            "{file_loc:.3f} | {line_loc:.3f} | {judge} | {cost} | {failure:.3f} | "
            "{latency:.0f} | {input_tokens} | {output_tokens} |".format(
                model=row.get("display_name", row.get("model_id", "unknown")),
                provider=row.get("provider", "unknown"),
                case_count=row.get("case_count", 0),
                tp=row.get("tp", 0),
                fp=row.get("fp", 0),
                fn=row.get("fn", 0),
                precision=row.get("precision", 0),
                recall=row.get("recall", 0),
                f1=row.get("f1", 0),
                f1_ci=_ci_label(row),
                file_loc=row.get("file_localization_accuracy", 0),
                line_loc=row.get("line_localization_accuracy", 0),
                judge=(
                    f"{row.get('judge_mean_explanation_quality'):.2f}"
                    if row.get("judge_mean_explanation_quality") is not None else "n/a"
                ),
                cost=(
                    f"{row.get('estimated_cost_usd'):.6f}"
                    if row.get("estimated_cost_usd") is not None else "n/a"
                ),
                failure=row.get("case_failure_rate", 0),
                latency=row.get("mean_latency_ms", 0),
                input_tokens=row.get("input_tokens", 0),
                output_tokens=row.get("output_tokens", 0),
            )
        )
    lines.extend([
        "",
        "## Ablation comparison",
        "",
        "| Model | Critic | RAG context | TP | FP | FN | Precision | Recall | F1 | F1 95% CI | File localization | Line localization |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for row in ablation_rows:
        lines.append(
            f"| {row.get('display_name', row.get('model_id'))} | "
            f"{'ON' if row.get('critic_enabled') else 'OFF'} | "
            f"{'ON' if row.get('rag_enabled') else 'OFF'} | "
            f"{row.get('tp', 0)} | {row.get('fp', 0)} | {row.get('fn', 0)} | "
            f"{row.get('precision', 0):.3f} | {row.get('recall', 0):.3f} | "
            f"{row.get('f1', 0):.3f} | {_ci_label(row)} | "
            f"{row.get('file_localization_accuracy', 0):.3f} | "
            f"{row.get('line_localization_accuracy', 0):.3f} |"
        )
    lines.extend([
        "",
        "## LLM-as-a-Judge (secondary)",
        "",
        f"- **Judge model:** {judge_model_name or 'not configured'}",
        f"- **Mean explanation-quality score:** {judge_mean:.2f}/5" if judge_mean is not None else "- **Mean explanation-quality score:** not available",
        "- Judge scores clarity, evidence-reference quality, actionability, and conciseness only.",
        "- Judge scores do not change TP, FP, FN, Precision, Recall, or F1.",
        "",
        "## Interpretation cautions",
        "",
        "1. Report the untouched holdout result as the headline result; use the development split for prompt/critic tuning.",
        "2. Compare model rows only when they used the same dataset checksum, prompt versions, split, matching tolerance, and ablation variant.",
        "3. Provider model aliases may be updated over time. The run metadata records the requested model name and configuration, but temperature 0 does not guarantee bit-identical hosted responses.",
        "4. Review `judge_audit.csv` and enter manual scores before making claims about judge reliability.",
        "5. Cost estimates are available only when token prices are explicitly supplied in the model config; no price is assumed.",
        "",
        "Holdout has 20 cases; differences of a few F1 points between models are not statistically meaningful.",
        "",
    ])
    path.write_text("\n".join(lines), encoding="utf-8")
