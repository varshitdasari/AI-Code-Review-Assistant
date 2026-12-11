from pathlib import Path


def test_workspace_auth_routes_are_registered_and_legacy_auth_is_preserved():
    test_path = Path(__file__).resolve()
    # Inside Docker container: /workspace/apps/api/tests -> /workspace/app/main.py
    container_main = test_path.parents[3] / "app" / "main.py"
    # Outside container from repo root: .../apps/api/tests -> .../apps/api/app/main.py
    local_main = test_path.parents[2] / "app" / "main.py"
    main_path = container_main if container_main.exists() else local_main
    main = main_path.read_text(encoding="utf-8")