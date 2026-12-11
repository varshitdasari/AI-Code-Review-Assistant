#!/usr/bin/env python3
"""Create a clean source ZIP, then run the release scanner against it."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
import zipfile

from scan_release import scan_zip

EXCLUDED_DIRS = {
    ".git", "secrets", "node_modules", "dist", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".venv", "venv", "coverage",
}
EXCLUDED_FILES = {".env", "models.json", ".DS_Store"}
EXCLUDED_SUFFIXES = {".pem", ".pyc", ".pyo", ".log"}


def should_exclude(relative: Path, output_path: Path) -> bool:
    if any(part.lower() in EXCLUDED_DIRS for part in relative.parts):
        return True
    name = relative.name
    if name in EXCLUDED_FILES:
        return True
    if name.startswith(".env.") and name != ".env.example":
        return True
    if relative.suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    if relative.as_posix().startswith("benchmarks/reports/") and name != ".gitkeep":
        return True
    return False


def package(source: Path, output: Path) -> list[str]:
    source = source.resolve()
    output = output.resolve()
    if not source.is_dir():
        raise ValueError(f"Source directory does not exist: {source}")
    if output == source or source in output.parents:
        # Output inside source risks capturing old release ZIPs in a later run.
        raise ValueError("Choose an output path outside the source project folder.")
    output.parent.mkdir(parents=True, exist_ok=True)

    included: list[tuple[Path, str]] = []
    for current, dirs, files in os.walk(source, topdown=True, followlinks=False):
        current_path = Path(current)
        dirs[:] = sorted(
            d for d in dirs
            if d.lower() not in EXCLUDED_DIRS and not (current_path / d).is_symlink()
        )
        for filename in sorted(files):
            file_path = current_path / filename
            if file_path.is_symlink() or not file_path.is_file():
                continue
            relative = file_path.relative_to(source)
            if should_exclude(relative, output):
                continue
            archive_name = (Path(source.name) / relative).as_posix()
            included.append((file_path, archive_name))

    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=8) as archive:
        for file_path, archive_name in included:
            archive.write(file_path, archive_name)

    errors = scan_zip(str(output))
    if errors:
        output.unlink(missing_ok=True)
        raise RuntimeError("Release scanner rejected package:\n" + "\n".join(errors))
    return [name for _, name in included]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=".", help="project root (default: current folder)")
    parser.add_argument("--output", required=True, help="ZIP destination outside the project root")
    args = parser.parse_args()
    try:
        names = package(Path(args.source), Path(args.output))
    except Exception as exc:
        print(f"PACKAGE FAILED: {exc}", file=sys.stderr)
        return 1
    print(f"PACKAGE CREATED: {args.output}")
    print(f"FILES INCLUDED: {len(names)}")
    print("RELEASE SCAN PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
