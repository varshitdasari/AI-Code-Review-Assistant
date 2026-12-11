import hashlib
import hmac
import json
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
import redis
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.auth import router as auth_router
from app.api.v1.ci import router as ci_router
from app.api.v1.workspace_auth import router as workspace_auth_router
from app.api.v1.workspace_access import router as workspace_access_router
from app.api.v1.workspace_chat import router as workspace_chat_router, ws_router as workspace_chat_ws_router
from app.database.models import (
    AuditEvent, CodeChunk, CodeFile, CodeImport, CodeReference, CodeSymbol, Repository,
)
from app.database.session import SessionLocal, initialize_database
from app.services.indexing_service import process_push_event, request_full_repository_index
from app.services.retrieval_service import hybrid_search
from app.services.review_service import review_pull_request

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("code-review-assistant")

@asynccontextmanager
async def lifespan(_app: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="AI Code Review Assistant",
    version="0.4.0",
    description="GitHub App with AST code intelligence, hybrid retrieval, PR review and private team workspace.",
    lifespan=lifespan,
)


app.include_router(auth_router)
app.include_router(dashboard_router)
app.include_router(ci_router)
app.include_router(workspace_auth_router)
app.include_router(workspace_access_router)
app.include_router(workspace_chat_router)
app.include_router(workspace_chat_ws_router)


class FullIndexRequest(BaseModel):
    repository_full_name: str = Field(min_length=3, max_length=255)
    installation_id: int = Field(gt=0)
    ref: str | None = Field(default=None, max_length=255)


class SearchRequest(BaseModel):
    repository_full_name: str = Field(min_length=3, max_length=255)
    query: str = Field(min_length=2, max_length=2000)
    limit: int = Field(default=8, ge=1, le=20)
    include_related: bool = True


def verify_github_signature(raw_body: bytes, signature_header: str | None) -> bool:
    if not settings.github_webhook_secret:
        return False
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        settings.github_webhook_secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """Protect interactive index/search endpoints from public unauthenticated use."""
    if not settings.api_access_token:
        raise HTTPException(
            status_code=503,
            detail="Set API_ACCESS_TOKEN in .env before using the indexing/search API.",
        )
    if not x_api_key or not hmac.compare_digest(x_api_key, settings.api_access_token):
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")


@app.get("/")
def root() -> dict:
    return {"application": settings.app_name, "phase": 3, "completed_phases": [1, 2], "status": "running"}


@app.get("/health")
def health() -> dict:
    """Liveness only: confirms the ASGI process is responding."""
    return {"status": "healthy"}


@app.get("/health/ready")
def readiness() -> dict:
    """Readiness: verifies PostgreSQL and Redis are reachable before traffic is sent."""
    try:
        with SessionLocal() as session:
            session.execute(text("SELECT 1"))
        client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2)
        try:
            client.ping()
        finally:
            client.close()
    except Exception as exc:
        logger.warning("Readiness check failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="A required service is not ready.") from exc
    return {"status": "ready", "dependencies": {"postgres": "ok", "redis": "ok"}}


@app.post("/webhooks/github")
async def github_webhook(
    request: Request,
    x_hub_signature_256: str | None = Header(default=None),
    x_github_event: str | None = Header(default=None),
    x_github_delivery: str | None = Header(default=None),
) -> dict:
    raw_body = await request.body()
    if not verify_github_signature(raw_body, x_hub_signature_256):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")
    if not x_github_delivery:
        raise HTTPException(status_code=400, detail="Missing GitHub delivery ID")
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc

    action = payload.get("action")
    is_supported_pr = x_github_event == "pull_request" and action in {
        "opened", "synchronize", "reopened"
    }
    is_push = x_github_event == "push"
    if not (is_supported_pr or is_push):
        return {"status": "ignored", "event": x_github_event, "action": action}

    repository_name = (payload.get("repository") or {}).get("full_name")
    pull_number = (payload.get("pull_request") or {}).get("number") if is_supported_pr else None

    # Store the GitHub delivery ID so retries don't index or comment twice.
    with SessionLocal() as session:
        event = session.scalar(
            select(AuditEvent).where(AuditEvent.delivery_id == x_github_delivery)
        )
        if event and event.status in {"processed", "processing"}:
            return {"status": "duplicate_ignored"}
        if event is None:
            event = AuditEvent(
                delivery_id=x_github_delivery,
                event_type=x_github_event or "unknown",
                repository=repository_name,
                pull_number=pull_number,
                status="processing",
            )
            session.add(event)
        else:
            event.status = "processing"
            event.detail = None
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            return {"status": "duplicate_ignored"}

    try:
        if is_push:
            result = await run_in_threadpool(process_push_event, payload)
            comments_posted = 0
            response = {"status": "indexed", **result, "delivery_id": x_github_delivery}
            detail = json.dumps(result, default=str)[:2000]
        else:
            comments_posted = await run_in_threadpool(review_pull_request, payload)
            response = {
                "status": "processed", "comments_posted": comments_posted,
                "delivery_id": x_github_delivery,
            }
            detail = f"comments_posted={comments_posted}"

        with SessionLocal() as session:
            event = session.scalar(
                select(AuditEvent).where(AuditEvent.delivery_id == x_github_delivery)
            )
            if event:
                event.status = "processed"
                event.detail = detail
                session.commit()
        return response
    except Exception as exc:
        logger.exception("GitHub event processing failed")
        with SessionLocal() as session:
            event = session.scalar(
                select(AuditEvent).where(AuditEvent.delivery_id == x_github_delivery)
            )
            if event:
                event.status = "failed"
                event.detail = str(exc)[:2000]
                session.commit()
        raise HTTPException(status_code=502, detail="GitHub event processing failed") from exc


@app.post("/api/v1/index/repository", dependencies=[Depends(require_api_key)])
async def index_repository_endpoint(request: FullIndexRequest) -> dict:
    try:
        return await run_in_threadpool(
            request_full_repository_index,
            request.repository_full_name,
            request.installation_id,
            request.ref,
        )
    except Exception as exc:
        logger.exception("Full repository indexing failed")
        raise HTTPException(status_code=502, detail=f"Repository indexing failed: {exc}") from exc


@app.post("/api/v1/search", dependencies=[Depends(require_api_key)])
def search_endpoint(request: SearchRequest) -> dict:
    with SessionLocal() as session:
        repository = session.scalar(
            select(Repository).where(Repository.full_name == request.repository_full_name)
        )
        if repository is None:
            raise HTTPException(
                status_code=404,
                detail="Repository is not indexed yet. Run POST /api/v1/index/repository first.",
            )
        return hybrid_search(
            session=session,
            repository=repository,
            query=request.query,
            limit=request.limit,
            include_related=request.include_related,
        )


@app.get(
    "/api/v1/repositories/{owner}/{repo}/status",
    dependencies=[Depends(require_api_key)],
)
def repository_index_status(owner: str, repo: str) -> dict:
    full_name = f"{owner}/{repo}"
    with SessionLocal() as session:
        repository = session.scalar(
            select(Repository).where(Repository.full_name == full_name)
        )
        if repository is None:
            raise HTTPException(status_code=404, detail="Repository has not been indexed")
        counts = {
            "files": session.scalar(
                select(func.count()).select_from(CodeFile).where(CodeFile.repository_id == repository.id)
            ) or 0,
            "chunks": session.scalar(
                select(func.count()).select_from(CodeChunk)
                .join(CodeFile, CodeFile.id == CodeChunk.code_file_id)
                .where(CodeFile.repository_id == repository.id)
            ) or 0,
            "symbols": session.scalar(
                select(func.count()).select_from(CodeSymbol)
                .join(CodeFile, CodeFile.id == CodeSymbol.code_file_id)
                .where(CodeFile.repository_id == repository.id)
            ) or 0,
            "imports": session.scalar(
                select(func.count()).select_from(CodeImport)
                .join(CodeFile, CodeFile.id == CodeImport.code_file_id)
                .where(CodeFile.repository_id == repository.id)
            ) or 0,
            "references": session.scalar(
                select(func.count()).select_from(CodeReference)
                .join(CodeFile, CodeFile.id == CodeReference.code_file_id)
                .where(CodeFile.repository_id == repository.id)
            ) or 0,
        }
        return {
            "repository": repository.full_name,
            "last_indexed_sha": repository.last_indexed_sha,
            "counts": counts,
        }
