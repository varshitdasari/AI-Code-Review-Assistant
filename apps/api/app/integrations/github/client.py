from __future__ import annotations

import base64
from urllib.parse import quote

import httpx

from app.config import settings


def github_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def get_pull_files(token: str, full_name: str, pull_number: int) -> list[dict]:
    """Fetch all changed PR files (GitHub returns at most 100 per page)."""
    url = f"{settings.github_api_url}/repos/{full_name}/pulls/{pull_number}/files"
    files: list[dict] = []
    page = 1
    while True:
        response = httpx.get(
            url,
            headers=github_headers(token),
            params={"per_page": 100, "page": page},
            timeout=15.0,
        )
        response.raise_for_status()
        page_files = response.json()
        if not isinstance(page_files, list):
            raise RuntimeError("GitHub returned an unexpected pull-request files response")
        files.extend(page_files)
        if len(page_files) < 100:
            break
        page += 1
    return files


def post_inline_comment(
    token: str,
    full_name: str,
    pull_number: int,
    commit_id: str,
    path: str,
    line: int,
    body: str,
) -> dict:
    url = f"{settings.github_api_url}/repos/{full_name}/pulls/{pull_number}/comments"
    payload = {
        "body": body,
        "commit_id": commit_id,
        "path": path,
        "line": line,
        "side": "RIGHT",
    }
    response = httpx.post(
        url, headers=github_headers(token), json=payload, timeout=15.0
    )
    response.raise_for_status()
    return response.json()


def get_repository(token: str, full_name: str) -> dict:
    response = httpx.get(
        f"{settings.github_api_url}/repos/{full_name}",
        headers=github_headers(token), timeout=20.0,
    )
    response.raise_for_status()
    return response.json()


def get_repository_tree(token: str, full_name: str, ref: str) -> dict:
    response = httpx.get(
        f"{settings.github_api_url}/repos/{full_name}/git/trees/{quote(ref, safe='')}",
        params={"recursive": "1"},
        headers=github_headers(token), timeout=30.0,
    )
    response.raise_for_status()
    return response.json()


def get_compare_files(token: str, full_name: str, base: str, head: str) -> dict:
    compare = f"{quote(base, safe='')}...{quote(head, safe='')}"
    response = httpx.get(
        f"{settings.github_api_url}/repos/{full_name}/compare/{compare}",
        headers=github_headers(token), timeout=30.0,
    )
    response.raise_for_status()
    return response.json()


def get_repository_file_content(
    token: str, full_name: str, path: str, ref: str
) -> tuple[str, str | None]:
    encoded_path = quote(path, safe="/")
    response = httpx.get(
        f"{settings.github_api_url}/repos/{full_name}/contents/{encoded_path}",
        params={"ref": ref},
        headers=github_headers(token),
        timeout=20.0,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("encoding") != "base64" or not payload.get("content"):
        raise RuntimeError(f"GitHub did not return base64 file content for {path}")
    raw = base64.b64decode(payload["content"])
    try:
        return raw.decode("utf-8"), payload.get("sha")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Source file is not valid UTF-8: {path}") from exc


def get_commit_sha(token: str, full_name: str, ref: str) -> str:
    response = httpx.get(
        f"{settings.github_api_url}/repos/{full_name}/commits/{quote(ref, safe='')}",
        headers=github_headers(token), timeout=20.0,
    )
    response.raise_for_status()
    return response.json()["sha"]


def upsert_pr_summary_comment(
    *,
    token: str,
    full_name: str,
    pull_number: int,
    body: str,
    marker: str = "<!-- ai-code-review-walkthrough -->",
) -> dict:
    """Create or update the single top-level PR walkthrough comment."""
    list_url = f"{settings.github_api_url}/repos/{full_name}/issues/{pull_number}/comments"
    response = httpx.get(
        list_url,
        headers=github_headers(token),
        params={"per_page": 100},
        timeout=15.0,
    )
    response.raise_for_status()
    comments = response.json()
    if isinstance(comments, list):
        for comment in comments:
            if not isinstance(comment, dict):
                continue
            existing_body = comment.get("body")
            comment_id = comment.get("id")
            if isinstance(existing_body, str) and marker in existing_body and comment_id:
                patch_url = f"{settings.github_api_url}/repos/{full_name}/issues/comments/{comment_id}"
                patch_resp = httpx.patch(
                    patch_url,
                    headers=github_headers(token),
                    json={"body": body},
                    timeout=15.0,
                )
                patch_resp.raise_for_status()
                return patch_resp.json()

    post_resp = httpx.post(
        list_url,
        headers=github_headers(token),
        json={"body": body},
        timeout=15.0,
    )
    post_resp.raise_for_status()
    return post_resp.json()
