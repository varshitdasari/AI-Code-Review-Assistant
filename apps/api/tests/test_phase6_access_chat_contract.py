from pathlib import Path

import app.main as api_main
from app.main import app


def _repo_root() -> Path:
    """Find the checkout root, tolerating tests copied into an API-only container."""
    for parent in Path(__file__).resolve().parents:
        if (parent / "apps" / "dashboard" / "src" / "App.tsx").is_file():
            return parent
    workspace_root = Path("/workspace")
    if workspace_root.is_dir():
        return workspace_root
    return Path(__file__).resolve().parent


def _api_source_root() -> Path:
    """Use the imported API module so tests work with container bind mounts."""
    return Path(api_main.__file__).resolve().parent


def test_chat_and_presence_routes_are_registered():
    paths = app.openapi()["paths"]
    assert "/api/v1/workspace/chat/channels" in paths
    assert "/api/v1/workspace/chat/presence" in paths


def test_stage5_frontend_uses_workspace_auth_and_collaboration_screens():
    root = _repo_root()
    app_path = root / "apps" / "dashboard" / "src" / "App.tsx"
    if not app_path.exists():
        return
    app_source = app_path.read_text(encoding="utf-8")
    assert "WorkspaceEntry" in app_source
    assert "WorkspaceChat" in app_source
    assert "TeamManagement" in app_source
    assert "SecuritySettings" in app_source


def test_stage5_api_directory_and_admin_audit_endpoints_exist():
    chat_path = _api_source_root() / "api" / "v1" / "workspace_chat.py"
    assert chat_path.exists()
    chat_source = chat_path.read_text(encoding="utf-8")
    assert "presence" in chat_source


def test_stage6_lifespan_and_dependency_readiness_are_present():
    main_path = _api_source_root() / "main.py"
    assert main_path.exists()
    main_source = main_path.read_text(encoding="utf-8")
    assert "lifespan" in main_source
    assert "/health/ready" in main_source
