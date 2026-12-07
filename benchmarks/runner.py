"""CLI entry point for the Phase 4 multi-model benchmark runner."""
from __future__ import annotations

# Support both `python -m benchmarks.runner` from the repository root and the
# same command inside the API container, where the application package is at /workspace/app.
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for candidate in (ROOT / "apps" / "api", ROOT / "packages"):
    if candidate.exists() and str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

import argparse
import hashlib
import json
import platform
import subprocess
import uuid
from datetime import datetime, timezone
from typing import Any

from benchmarks.dataset_loader import load_dataset, validate_canonical_dataset
from benchmarks.judge_audit import create_audit_sheet
from benchmarks.llm_judge import judge_case
from benchmarks.metrics import aggregate_metrics, score_case
from benchmarks.prompts import critic_system_prompt, judge_system_prompt, review_system_prompt
from benchmarks.reporting import write_csv, write_jsonl, write_markdown_report
from benchmarks.review_adapter import run_review_case
from benchmarks.schemas import ModelConfiguration, ModelProfile

DEFAULT_DATASET = "datasets/phase4/code_review_benchmark_v1.jsonl"
DEFAULT_CONFIG = "benchmarks/configs/models.json"
PRIMARY_VARIANT = "critic_on_rag_on"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _git_commit(root: Path) -> str | None:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, stderr=subprocess.DEVNULL, text=True
        ).strip()
    except Exception:
        return None


def _make_run_id() -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{timestamp}_{uuid.uuid4().hex[:8]}"


def _load_config(path: Path) -> ModelConfiguration:
    if not path.is_file():
        raise FileNotFoundError(
            f"Model config not found: {path}. Copy models.example.json to models.json and edit it first."
        )
    config = ModelConfiguration.model_validate_json(path.read_text(encoding="utf-8"))
    enabled = [item for item in config.models if item.enabled]
    if not enabled:
        raise ValueError("No candidate models are enabled in the model config")
    return config


def _variants(run_ablations: bool) -> list[dict[str, Any]]:
    if not run_ablations:
        return [{"name": PRIMARY_VARIANT, "critic_enabled": True, "rag_enabled": True}]
    return [
        {"name": "critic_on_rag_on", "critic_enabled": True, "rag_enabled": True},
        {"name": "critic_off_rag_on", "critic_enabled": False, "rag_enabled": True},
        {"name": "critic_on_rag_off", "critic_enabled": True, "rag_enabled": False},
        {"name": "critic_off_rag_off", "critic_enabled": False, "rag_enabled": False},
    ]


def _failed_execution(case_id: str, error: Exception, critic: bool, rag: bool) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "predicted_findings": [],
        "static_findings": [],
        "raw_outputs": [],
        "errors": [{"stage": "runner", "error": str(error)}],
        "status": "failed",
        "latency_ms": 0,
        "wall_time_ms": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "critic_enabled": critic,
        "rag_enabled": rag,
        "rag_context_items": 0,
    }


def _model_profile_snapshot(profile: ModelProfile) -> dict[str, Any]:
    return profile.model_dump(exclude_none=True)


def _aggregate_for_model(
    profile: ModelProfile,
    variant: dict[str, Any],
    rows: list[dict[str, Any]],
    *,
    line_tolerance: int,
    require_same_rule_id: bool,
) -> dict[str, Any]:
    metrics = aggregate_metrics(
        rows,
        line_tolerance=line_tolerance,
        require_same_rule_id=require_same_rule_id,
    )
    total_latency = sum(int(row.get("latency_ms", 0)) for row in rows)
    total_wall = sum(int(row.get("wall_time_ms", 0)) for row in rows)
    input_tokens = sum(int(row.get("input_tokens", 0)) for row in rows)
    output_tokens = sum(int(row.get("output_tokens", 0)) for row in rows)
    mean_latency = total_latency / len(rows) if rows else 0
    estimated_cost: float | None = None
    if (
        profile.input_cost_per_1m_tokens_usd is not None
        and profile.output_cost_per_1m_tokens_usd is not None
    ):
        estimated_cost = (
            input_tokens * profile.input_cost_per_1m_tokens_usd
            + output_tokens * profile.output_cost_per_1m_tokens_usd
        ) / 1_000_000
    return {
        "model_id": profile.id,
        "display_name": profile.display_name,
        "provider": profile.provider,
        "model": profile.model,
        "variant": variant["name"],
        "critic_enabled": variant["critic_enabled"],
        "rag_enabled": variant["rag_enabled"],
        **metrics,
        "total_model_latency_ms": total_latency,
        "total_wall_time_ms": total_wall,
        "mean_latency_ms": round(mean_latency, 2),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "estimated_cost_usd": round(estimated_cost, 8) if estimated_cost is not None else None,
    }


def run_benchmark(args: argparse.Namespace) -> Path:
    dataset_path = (ROOT / args.dataset).resolve()
    config_path = (ROOT / args.model_config).resolve()
    output_root = (ROOT / args.output_dir).resolve()
    output_root.mkdir(parents=True, exist_ok=True)

    cases = load_dataset(dataset_path)
    if dataset_path.name == "code_review_benchmark_v1.jsonl":
        validate_canonical_dataset(cases)
    if args.split in {"holdout", "all"} and not args.confirm_holdout:
        raise ValueError(
            "The holdout cases are reserved for final reporting. Re-run with "
            "--confirm-holdout only after freezing prompts, models, and critic configuration."
        )
    selected_cases = cases if args.split == "all" else [case for case in cases if case.split == args.split]
    if not selected_cases:
        raise ValueError(f"No cases found for split {args.split}")

    config = _load_config(config_path)
    profiles = [item for item in config.models if item.enabled]
    if args.model_id:
        profiles = [item for item in profiles if item.id == args.model_id]
        if not profiles:
            raise ValueError(f"Model id {args.model_id!r} is not enabled in {config_path}")
    judge_profile = config.judge if config.judge and config.judge.enabled and not args.skip_judge else None

    variants = _variants(args.run_ablations)
    run_started_at = datetime.now(timezone.utc)
    run_id = _make_run_id()
    run_dir = output_root / run_id
    run_dir.mkdir(parents=True, exist_ok=False)

    case_rows: list[dict[str, Any]] = []
    raw_rows: list[dict[str, Any]] = []
    judge_rows: list[dict[str, Any]] = []
    metrics_rows: list[dict[str, Any]] = []
    primary_rows: list[dict[str, Any]] = []
    ablation_rows: list[dict[str, Any]] = []
    judge_errors: list[dict[str, str]] = []

    for profile in profiles:
        for variant in variants:
            variant_rows: list[dict[str, Any]] = []
            for case in selected_cases:
                try:
                    execution = run_review_case(
                        case,
                        profile,
                        critic_enabled=variant["critic_enabled"],
                        rag_enabled=variant["rag_enabled"],
                        min_confidence=config.defaults.min_confidence,
                    )
                except Exception as exc:
                    execution = _failed_execution(
                        case.case_id, exc, variant["critic_enabled"], variant["rag_enabled"]
                    )

                expected = [item.model_dump() for item in case.expected_findings]
                predicted = execution.get("predicted_findings", [])
                case_metrics = score_case(
                    expected,
                    predicted,
                    line_tolerance=config.defaults.line_tolerance,
                    require_same_rule_id=config.defaults.require_same_rule_id,
                )
                row = {
                    "run_id": run_id,
                    "split": case.split,
                    "dataset_version": case.dataset_version,
                    "case_id": case.case_id,
                    "case_type": case.case_type,
                    "model_id": profile.id,
                    "display_name": profile.display_name,
                    "provider": profile.provider,
                    "model": profile.model,
                    "variant": variant["name"],
                    "expected_findings": expected,
                    "predicted_findings": predicted,
                    "static_findings": execution.get("static_findings", []),
                    "case_metrics": case_metrics,
                    "status": execution.get("status", "failed"),
                    "errors": execution.get("errors", []),
                    "latency_ms": execution.get("latency_ms", 0),
                    "wall_time_ms": execution.get("wall_time_ms", 0),
                    "input_tokens": execution.get("input_tokens", 0),
                    "output_tokens": execution.get("output_tokens", 0),
                    "critic_enabled": variant["critic_enabled"],
                    "rag_enabled": variant["rag_enabled"],
                    "rag_context_items": execution.get("rag_context_items", 0),
                }
                case_rows.append(row)
                variant_rows.append(row)
                for raw in execution.get("raw_outputs", []):
                    raw_rows.append({
                        "run_id": run_id,
                        "case_id": case.case_id,
                        "model_id": profile.id,
                        "variant": variant["name"],
                        **raw,
                    })

                # Judge only the primary pipeline to keep judge costs independent
                # from the factorial ablation. It never receives ground-truth labels.
                if (
                    judge_profile is not None
                    and variant["name"] == PRIMARY_VARIANT
                    and predicted
                ):
                    try:
                        judged = judge_case(case, predicted, judge_profile)
                        judge_rows.append({
                            "run_id": run_id,
                            "model_id": profile.id,
                            "variant": variant["name"],
                            **judged,
                        })
                    except Exception as exc:
                        judge_errors.append({
                            "case_id": case.case_id,
                            "tested_model_id": profile.id,
                            "error": str(exc),
                        })

            summary_row = _aggregate_for_model(
                profile,
                variant,
                variant_rows,
                line_tolerance=config.defaults.line_tolerance,
                require_same_rule_id=config.defaults.require_same_rule_id,
            )
            metrics_rows.append(summary_row)
            ablation_rows.append(summary_row)
            if variant["name"] == PRIMARY_VARIANT:
                primary_rows.append(summary_row)

    primary_rows.sort(key=lambda item: (item["f1"], item["precision"], item["recall"]), reverse=True)
    ablation_rows.sort(key=lambda item: (item["model_id"], item["variant"]))
    write_jsonl(run_dir / "case_results.jsonl", case_rows)
    write_jsonl(run_dir / "raw_outputs.jsonl", raw_rows)
    write_jsonl(run_dir / "judge_scores.jsonl", judge_rows)
    write_csv(run_dir / "metrics.csv", metrics_rows)
    write_csv(run_dir / "model_comparison.csv", primary_rows)
    write_csv(run_dir / "ablation.csv", ablation_rows)

    judge_values_by_model: dict[str, list[float]] = {}
    judge_values = [
        item["explanation_quality"]
        for row in judge_rows
        for item in row.get("scores", [])
    ]
    for row in judge_rows:
        values = [item["explanation_quality"] for item in row.get("scores", [])]
        judge_values_by_model.setdefault(str(row.get("model_id")), []).extend(values)
    for row in primary_rows:
        model_values = judge_values_by_model.get(str(row.get("model_id")), [])
        row["judge_mean_explanation_quality"] = (
            round(sum(model_values) / len(model_values), 4) if model_values else None
        )
    judge_mean = sum(judge_values) / len(judge_values) if judge_values else None
    # Re-write after judge aggregation so the comparison CSV contains a
    # per-candidate secondary quality score alongside (not inside) objective F1.
    write_csv(run_dir / "model_comparison.csv", primary_rows)
    judge_name = judge_profile.display_name if judge_profile else None
    if judge_rows:
        create_audit_sheet(
            run_dir / "judge_scores.jsonl",
            run_dir / "judge_audit.csv",
            sample_size=args.judge_audit_sample_size,
            seed=args.judge_audit_seed,
        )
    else:
        write_csv(
            run_dir / "judge_audit.csv",
            [],
            ["model_id", "case_id", "finding_id", "judge_score", "human_score", "human_notes"],
        )

    metadata = {
        "run_id": run_id,
        "started_at_utc": run_started_at.isoformat(),
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "project_commit": _git_commit(ROOT),
        "phase4_benchmark_version": "1.0.0",
        "dataset_path": str(dataset_path.relative_to(ROOT)) if dataset_path.is_relative_to(ROOT) else str(dataset_path),
        "dataset_sha256": _sha256(dataset_path),
        "dataset_version": selected_cases[0].dataset_version,
        "split": args.split,
        "case_count": len(selected_cases),
        "model_config_path": str(config_path.relative_to(ROOT)) if config_path.is_relative_to(ROOT) else str(config_path),
        "model_config_sha256": _sha256(config_path),
        "models": [_model_profile_snapshot(profile) for profile in profiles],
        "judge_model": _model_profile_snapshot(judge_profile) if judge_profile else None,
        "temperature": config.defaults.temperature,
        "line_tolerance": config.defaults.line_tolerance,
        "require_same_rule_id": config.defaults.require_same_rule_id,
        "min_confidence": config.defaults.min_confidence,
        "prompt_versions": {
            "review": config.defaults.prompt_version,
            "critic": config.defaults.critic_prompt_version,
            "judge": config.defaults.judge_prompt_version,
        },
        "prompt_sha256": {
            "review_security": hashlib.sha256(review_system_prompt("security").encode("utf-8")).hexdigest(),
            "review_quality": hashlib.sha256(review_system_prompt("quality").encode("utf-8")).hexdigest(),
            "critic": hashlib.sha256(critic_system_prompt().encode("utf-8")).hexdigest(),
            "judge": hashlib.sha256(judge_system_prompt().encode("utf-8")).hexdigest(),
        },
        "variants": variants,
        "judge_errors": judge_errors,
        "judge_mean_explanation_quality": round(judge_mean, 4) if judge_mean is not None else None,
        "judge_audit_sample_size": args.judge_audit_sample_size,
        "judge_audit_seed": args.judge_audit_seed,
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "limitations": [
            "temperature=0 improves repeatability but does not guarantee bit-identical provider output",
            "provider model aliases, server versions, and hardware may change over time",
            "RAG ablation uses the versioned per-case context fixtures in the dataset; it does not benchmark live pgvector retrieval recall",
            "cost is estimated only when explicit per-token prices are configured for a model profile",
        ],
    }
    (run_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8"
    )
    (run_dir / "model_config_snapshot.json").write_text(
        json.dumps(config.model_dump(exclude_none=True), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    write_markdown_report(
        run_dir / "report.md",
        run_id=run_id,
        split=args.split,
        model_rows=primary_rows,
        ablation_rows=ablation_rows,
        judge_mean=judge_mean,
        judge_model_name=judge_name,
    )
    (run_dir / "summary.json").write_text(
        json.dumps({
            "run_id": run_id,
            "split": args.split,
            "model_comparison": primary_rows,
            "ablation": ablation_rows,
            "judge_mean_explanation_quality": judge_mean,
            "judge_errors": judge_errors,
        }, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return run_dir


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the reproducible Phase 4 code-review benchmark"
    )
    parser.add_argument("--model-config", default=DEFAULT_CONFIG)
    parser.add_argument("--dataset", default=DEFAULT_DATASET)
    parser.add_argument("--split", choices=("dev", "holdout", "all"), default="dev")
    parser.add_argument("--model-id", help="Run one enabled model profile; default runs all enabled profiles")
    parser.add_argument("--run-ablations", action="store_true", help="Run all four critic/RAG combinations")
    parser.add_argument("--skip-judge", action="store_true", help="Skip the independent explanation-quality judge")
    parser.add_argument("--confirm-holdout", action="store_true", help="Confirm prompts/models are frozen before holdout")
    parser.add_argument("--output-dir", default="benchmarks/reports")
    parser.add_argument("--judge-audit-sample-size", type=int, default=20)
    parser.add_argument("--judge-audit-seed", type=int, default=2026)
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        run_dir = run_benchmark(args)
    except Exception as exc:
        parser.error(str(exc))
        return
    print(f"Benchmark completed. Reports: {run_dir}")
    print(f"Primary report: {run_dir / 'report.md'}")


if __name__ == "__main__":
    main()
