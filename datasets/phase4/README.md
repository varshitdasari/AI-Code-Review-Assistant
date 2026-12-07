# Phase 4 benchmark dataset — version 1.1.0

`build_dataset.py` deterministically regenerates `code_review_benchmark_v1.jsonl`.
The filename is retained for compatibility with the runner's default dataset path;
each JSONL record carries `dataset_version: "1.1.0"`.

The v1.1.0 corpus contains exactly 50 cases: 30 development cases and 20
untouched holdout cases. The category distribution is 28 security cases, 12
code-quality cases, and 10 clean negative examples. Six cases contain 2–3
expected findings in the same file (four development and two holdout cases).
Four cases are 15–30 lines long and mark only a subset of lines as changed
(two development and two holdout cases). Every expected finding points to the
declared file and a changed line.

At least 15 cases include `rag_context`; the generated corpus currently has 19.
The contexts are fixed, curated fixtures representing callers, callees,
sanitizers, configuration constants, or other nearby code. They occur in both
splits and include clean examples with safe guards so the RAG-on/off ablation
can measure whether context helps avoid false positives as well as identify
vulnerabilities. This is a controlled context ablation, not a measurement of
live pgvector retrieval quality.

- `dev`: use for prompt, threshold, and critic iteration.
- `holdout`: do not inspect or tune against these cases before the final run.
- `changed_lines`: 1-based lines considered part of the hypothetical PR diff;
  longer files may include unchanged surrounding context.
- `expected_findings`: reviewed ground truth; rule IDs must be canonical IDs
  defined in `benchmarks/rules.py`.

To add or correct a case, update `build_dataset.py`, regenerate the JSONL, and
preserve an audit trail in project change history. Validate the JSONL with the
dataset loader and run the benchmark tests before evaluating models.
