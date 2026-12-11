from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.scan_release import scan_zip  # noqa: E402


def _archive(tmp_path: Path, entries: dict[str, str]) -> Path:
    archive_path = tmp_path / "test-release.zip"
    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return archive_path


def test_release_scan_allows_env_example_placeholders(tmp_path: Path) -> None:
    archive = _archive(
        tmp_path,
        {"project/.env.example": "API_ACCESS_TOKEN=REPLACE_WITH_A_LONG_RANDOM_TOKEN\n"},
    )
    assert scan_zip(str(archive)) == []


def test_release_scan_rejects_private_paths_and_files(tmp_path: Path) -> None:
    archive = _archive(
        tmp_path,
        {
            "project/.env": "DO_NOT_INCLUDE=true\n",
            "project/secrets/app.pem": "not-a-real-key",
        },
    )
    errors = scan_zip(str(archive))
    assert any("forbidden file: .env" in error for error in errors)
    assert any("forbidden directory: secrets" in error for error in errors)


def test_release_scan_rejects_generated_dependencies_and_models_config(tmp_path: Path) -> None:
    archive = _archive(
        tmp_path,
        {
            "project/apps/dashboard/node_modules/pkg/index.js": "module.exports = 1;",
            "project/benchmarks/configs/models.json": "{}",
            "project/apps/dashboard/dist/index.js": "export {};",
        },
    )
    errors = scan_zip(str(archive))
    assert any("node_modules" in error for error in errors)
    assert any("models.json" in error for error in errors)
    assert any("dist" in error for error in errors)


def test_release_scan_rejects_a_credential_assignment(tmp_path: Path) -> None:
    fake_value = "R" * 36
    archive = _archive(
        tmp_path,
        {"project/config.py": f'API_SECRET = "{fake_value}"\n'},
    )
    errors = scan_zip(str(archive))
    assert any("credential-assignment" in error for error in errors)


def test_release_scan_rejects_a_github_token_shape(tmp_path: Path) -> None:
    fake_token = "ghp_" + ("A" * 36)
    archive = _archive(
        tmp_path,
        {"project/config.txt": f"token={fake_token}\n"},
    )
    errors = scan_zip(str(archive))
    assert any("github-token" in error for error in errors)


def test_release_scan_rejects_path_traversal(tmp_path: Path) -> None:
    archive = _archive(tmp_path, {"../outside.txt": "bad path"})
    errors = scan_zip(str(archive))
    assert any("unsafe archive path" in error for error in errors)
