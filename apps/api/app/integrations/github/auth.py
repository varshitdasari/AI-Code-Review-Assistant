import time
import jwt
import httpx
from app.config import settings


def create_app_jwt() -> str:
    if not settings.github_app_id:
        raise RuntimeError("GITHUB_APP_ID is not configured")

    with open(settings.github_private_key_path, "r", encoding="utf-8") as key_file:
        private_key = key_file.read()

    now = int(time.time())
    payload = {
        "iat": now - 30,
        "exp": now + 8 * 60,
        "iss": settings.github_app_id,
    }
    return jwt.encode(payload, private_key, algorithm="RS256")


def get_installation_token(installation_id: int) -> str:
    app_jwt = create_app_jwt()
    url = (
        f"{settings.github_api_url}/app/installations/"
        f"{installation_id}/access_tokens"
    )
    response = httpx.post(
        url,
        headers={
            "Authorization": f"Bearer {app_jwt}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        timeout=8.0,
    )
    response.raise_for_status()
    return response.json()["token"]
