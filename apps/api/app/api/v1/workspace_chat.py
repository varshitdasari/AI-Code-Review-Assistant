from __future__ import annotations
import asyncio, json, re, secrets, time
from datetime import datetime, timezone
from urllib.parse import urlparse
from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session
import redis
import redis.asyncio as aioredis
from app.config import settings
from app.api.v1.workspace_auth import (WorkspacePrincipal, get_workspace_principal, get_db,
    SESSION_COOKIE, _require_csrf, _audit, _as_utc)
from app.database.models import (WorkspaceChatChannel, WorkspaceChatChannelMember,
    Workspace, WorkspaceChatMessage, WorkspaceMembership, WorkspaceSession, WorkspaceUser)
from app.services.workspace_security import hash_token
from app.services.workspace_access import require_role

router = APIRouter(prefix="/api/v1/workspace/chat", tags=["workspace team chat"])
ws_router = APIRouter(tags=["workspace team chat realtime"])

class ChannelCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    private: bool = False
    member_user_ids: list[int] = Field(default_factory=list, max_length=100)

class DirectCreate(BaseModel):
    user_id: int | None = Field(default=None, gt=0)
    user_ids: list[int] = Field(default_factory=list, max_length=9)

class MessageCreate(BaseModel):
    body: str = Field(min_length=1, max_length=8000)


def _channel_member(db: Session, channel: WorkspaceChatChannel, user_id: int) -> bool:
    if channel.channel_type == "public":
        return True
    return db.scalar(select(WorkspaceChatChannelMember.id).where(
        WorkspaceChatChannelMember.channel_id == channel.id,
        WorkspaceChatChannelMember.user_id == user_id)) is not None


def _ensure_public_membership(db: Session, principal: WorkspacePrincipal) -> None:
    channels = db.scalars(select(WorkspaceChatChannel).where(
        WorkspaceChatChannel.workspace_id == principal.workspace.id,
        WorkspaceChatChannel.channel_type == "public", WorkspaceChatChannel.archived_at.is_(None))).all()
    for channel in channels:
        exists = db.scalar(select(WorkspaceChatChannelMember.id).where(
            WorkspaceChatChannelMember.channel_id == channel.id,
            WorkspaceChatChannelMember.user_id == principal.user.id))
        if not exists:
            db.add(WorkspaceChatChannelMember(channel_id=channel.id, user_id=principal.user.id,
                                              added_by_user_id=channel.created_by_user_id))
    if channels:
        db.commit()


def _seed_channels(db: Session, principal: WorkspacePrincipal) -> None:
    existing = db.scalar(select(WorkspaceChatChannel.id).where(
        WorkspaceChatChannel.workspace_id == principal.workspace.id).limit(1))
    if existing:
        return
    for name in ("general", "engineering", "reviews", "announcements"):
        slug = name
        channel = WorkspaceChatChannel(workspace_id=principal.workspace.id, name=name.title(),
            slug=slug, channel_type="public", created_by_user_id=principal.user.id)
        db.add(channel)
        db.flush()
        db.add(WorkspaceChatChannelMember(channel_id=channel.id, user_id=principal.user.id,
                                          added_by_user_id=principal.user.id))
    db.commit()


def _get_channel(db: Session, principal: WorkspacePrincipal, channel_id: int) -> WorkspaceChatChannel:
    channel = db.get(WorkspaceChatChannel, channel_id)
    if channel is None or channel.workspace_id != principal.workspace.id or channel.archived_at is not None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    if not _channel_member(db, channel, principal.user.id):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return channel


def _message_dict(message: WorkspaceChatMessage, sender: WorkspaceUser) -> dict:
    return {"id": message.id, "channel_id": message.channel_id, "sender": {
        "id": sender.id, "username": sender.username, "display_name": sender.display_name},
        "body": message.body, "created_at": message.created_at.astimezone(timezone.utc).isoformat()}


def _publish(workspace_id: int, channel_id: int, payload: dict) -> None:
    client = redis.Redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=2, socket_timeout=2)
    try:
        client.publish(f"workspace:{workspace_id}:chat:{channel_id}", json.dumps(payload, separators=(",", ":")))
    finally:
        client.close()

@router.get("/channels")
def list_channels(principal: WorkspacePrincipal = Depends(get_workspace_principal),
                  db: Session = Depends(get_db)) -> dict:
    _seed_channels(db, principal)
    _ensure_public_membership(db, principal)
    rows = db.scalars(select(WorkspaceChatChannel).where(
        WorkspaceChatChannel.workspace_id == principal.workspace.id,
        WorkspaceChatChannel.archived_at.is_(None),
        or_(WorkspaceChatChannel.channel_type == "public",
            WorkspaceChatChannel.id.in_(select(WorkspaceChatChannelMember.channel_id).where(
                WorkspaceChatChannelMember.user_id == principal.user.id)))
    ).order_by(WorkspaceChatChannel.channel_type, WorkspaceChatChannel.name)).all()
    items = []
    for channel in rows:
        participants = db.scalars(
            select(WorkspaceUser)
            .join(WorkspaceChatChannelMember, WorkspaceChatChannelMember.user_id == WorkspaceUser.id)
            .where(WorkspaceChatChannelMember.channel_id == channel.id)
            .order_by(WorkspaceUser.display_name)
        ).all()
        items.append({
            "id": channel.id,
            "name": channel.name,
            "slug": channel.slug,
            "type": channel.channel_type,
            "created_at": channel.created_at.isoformat(),
            "participants": [{"id": person.id, "username": person.username,
                              "display_name": person.display_name} for person in participants],
        })
    return {"items": items}


@router.get("/people")
def list_chat_people(principal: WorkspacePrincipal = Depends(get_workspace_principal),
                     db: Session = Depends(get_db)) -> dict:
    """Return the current workspace directory for starting private conversations."""
    rows = db.execute(
        select(WorkspaceMembership, WorkspaceUser)
        .join(WorkspaceUser, WorkspaceUser.id == WorkspaceMembership.user_id)
        .where(
            WorkspaceMembership.workspace_id == principal.workspace.id,
            WorkspaceMembership.status == "active",
            WorkspaceUser.is_active.is_(True),
        )
        .order_by(WorkspaceUser.display_name, WorkspaceUser.username)
    ).all()
    return {"items": [
        {"id": user.id, "username": user.username,
         "display_name": user.display_name, "role": membership.role}
        for membership, user in rows if user.id != principal.user.id
    ]}

@router.post("/channels", status_code=201)
def create_channel(payload: ChannelCreate, request: Request,
                   principal: WorkspacePrincipal = Depends(get_workspace_principal),
                   db: Session = Depends(get_db)) -> dict:
    _require_csrf(request, principal)
    require_role(principal, "owner", "workspace_admin", "reviewer")
    name = " ".join(payload.name.split())
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:100]
    if not slug:
        raise HTTPException(status_code=422, detail="Channel name is invalid.")
    if db.scalar(select(WorkspaceChatChannel.id).where(
        WorkspaceChatChannel.workspace_id == principal.workspace.id,
        WorkspaceChatChannel.slug == slug)):
        raise HTTPException(status_code=409, detail="A channel with this name already exists.")
    channel = WorkspaceChatChannel(workspace_id=principal.workspace.id, name=name,
        slug=slug, channel_type="private" if payload.private else "public",
        created_by_user_id=principal.user.id)
    db.add(channel); db.flush()
    member_ids = set(payload.member_user_ids) | {principal.user.id}
    if payload.private and len(member_ids) > 100:
        raise HTTPException(status_code=422, detail="Too many channel members.")
    for user_id in member_ids:
        membership = db.scalar(select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == principal.workspace.id,
            WorkspaceMembership.user_id == user_id, WorkspaceMembership.status == "active"))
        if membership is None:
            raise HTTPException(status_code=404, detail="One or more members were not found.")
        db.add(WorkspaceChatChannelMember(channel_id=channel.id, user_id=user_id,
                                          added_by_user_id=principal.user.id))
    _audit(db, principal.workspace.id, "chat.channel_created", actor_user_id=principal.user.id,
           target_type="chat_channel", target_id=channel.id, details={"type": channel.channel_type})
    db.commit()
    return {"id": channel.id, "name": channel.name, "slug": channel.slug, "type": channel.channel_type}

@router.post("/direct", status_code=200)
def open_direct(payload: DirectCreate, request: Request,
                principal: WorkspacePrincipal = Depends(get_workspace_principal),
                db: Session = Depends(get_db)) -> dict:
    _require_csrf(request, principal)
    target_ids = set(payload.user_ids)
    if payload.user_id is not None:
        target_ids.add(payload.user_id)
    target_ids.discard(principal.user.id)
    if not target_ids or len(target_ids) > 9:
        raise HTTPException(status_code=422, detail="A direct conversation needs 1–9 other members.")
    active_ids = set(db.scalars(select(WorkspaceMembership.user_id).where(
        WorkspaceMembership.workspace_id == principal.workspace.id,
        WorkspaceMembership.user_id.in_(target_ids), WorkspaceMembership.status == "active")).all())
    if active_ids != target_ids:
        raise HTTPException(status_code=404, detail="One or more workspace members were not found.")
    participant_ids = sorted(target_ids | {principal.user.id})
    key = ":".join(map(str, participant_ids))
    channel = db.scalar(select(WorkspaceChatChannel).where(
        WorkspaceChatChannel.workspace_id == principal.workspace.id,
        WorkspaceChatChannel.direct_key == key))
    if channel is None:
        channel = WorkspaceChatChannel(workspace_id=principal.workspace.id,
            name="Direct conversation", slug=f"dm-{key.replace(':','-')}",
            channel_type="direct", direct_key=key, created_by_user_id=principal.user.id)
        db.add(channel); db.flush()
        db.add_all([WorkspaceChatChannelMember(channel_id=channel.id, user_id=user_id,
            added_by_user_id=principal.user.id) for user_id in participant_ids])
        _audit(db, principal.workspace.id, "chat.direct_created", actor_user_id=principal.user.id,
               target_type="chat_channel", target_id=channel.id)
        db.commit()
    return {"id": channel.id, "type": "direct"}

@router.get("/channels/{channel_id}/messages")
def list_messages(channel_id: int, before_id: int | None = Query(default=None, gt=0),
                  limit: int = Query(default=50, ge=1, le=100),
                  principal: WorkspacePrincipal = Depends(get_workspace_principal),
                  db: Session = Depends(get_db)) -> dict:
    channel = _get_channel(db, principal, channel_id)
    query = select(WorkspaceChatMessage, WorkspaceUser).join(
        WorkspaceUser, WorkspaceUser.id == WorkspaceChatMessage.sender_user_id).where(
        WorkspaceChatMessage.channel_id == channel.id,
        WorkspaceChatMessage.deleted_at.is_(None))
    if before_id:
        query = query.where(WorkspaceChatMessage.id < before_id)
    rows = db.execute(query.order_by(WorkspaceChatMessage.id.desc()).limit(limit)).all()
    items = [_message_dict(m, u) for m,u in reversed(rows)]
    member = db.scalar(select(WorkspaceChatChannelMember).where(
        WorkspaceChatChannelMember.channel_id == channel.id,
        WorkspaceChatChannelMember.user_id == principal.user.id))
    if member:
        member.last_read_at = datetime.now(timezone.utc); db.commit()
    return {"items": items, "has_more": len(rows) == limit}

@router.post("/channels/{channel_id}/messages", status_code=201)
def send_message(channel_id: int, payload: MessageCreate, request: Request,
                 principal: WorkspacePrincipal = Depends(get_workspace_principal),
                 db: Session = Depends(get_db)) -> dict:
    _require_csrf(request, principal)
    require_role(principal, "owner", "workspace_admin", "reviewer")
    channel = _get_channel(db, principal, channel_id)
    body = payload.body.strip()
    if not body:
        raise HTTPException(status_code=422, detail="Message cannot be blank.")
    message = WorkspaceChatMessage(channel_id=channel.id, sender_user_id=principal.user.id, body=body)
    db.add(message); db.flush()
    result = _message_dict(message, principal.user)
    db.commit()
    try:
        _publish(principal.workspace.id, channel.id, {"type": "message", "message": result})
    except redis.RedisError:
        # Message remains durable; clients can fetch it from message history.
        pass
    return result

@router.get("/presence")
def list_presence(principal: WorkspacePrincipal = Depends(get_workspace_principal),
                  db: Session = Depends(get_db)) -> dict:
    require_role(principal, "owner", "workspace_admin")
    client = redis.Redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=2, socket_timeout=2)
    now = time.time(); key = f"workspace:{principal.workspace.id}:presence"
    try:
        expired_ids = client.zrangebyscore(key, "-inf", now)
        if expired_ids:
            client.zremrangebyscore(key, "-inf", now)
            client.hdel(f"{key}:users", *expired_ids)
        connection_ids = client.zrangebyscore(key, now, "+inf")
        user_ids = set()
        if connection_ids:
            mapping = client.hmget(f"{key}:users", connection_ids)
            user_ids = {int(v) for v in mapping if v and str(v).isdigit()}
    except redis.RedisError as exc:
        raise HTTPException(status_code=503, detail="Presence service is temporarily unavailable.") from exc
    finally:
        client.close()
    members = db.execute(select(WorkspaceMembership, WorkspaceUser).join(
        WorkspaceUser, WorkspaceUser.id == WorkspaceMembership.user_id).where(
        WorkspaceMembership.workspace_id == principal.workspace.id,
        WorkspaceMembership.status == "active").order_by(WorkspaceUser.display_name)).all()
    latest = {}
    sessions = db.scalars(select(WorkspaceSession).where(
        WorkspaceSession.workspace_id == principal.workspace.id,
        WorkspaceSession.revoked_at.is_(None))).all()
    for sess in sessions:
        if sess.user_id not in latest or _as_utc(sess.last_seen_at) > latest[sess.user_id]:
            latest[sess.user_id] = _as_utc(sess.last_seen_at)
    return {"items": [{"user_id": u.id, "username": u.username,
        "display_name": u.display_name, "role": m.role,
        "status": "online" if u.id in user_ids else "offline",
        "last_seen_at": latest.get(u.id).isoformat() if latest.get(u.id) else None}
        for m,u in members]}

def _ws_identity(websocket: WebSocket):
    raw = websocket.cookies.get(SESSION_COOKIE)
    if not raw:
        return None
    from app.database.session import SessionLocal
    db = SessionLocal()
    try:
        session = db.scalar(select(WorkspaceSession).where(WorkspaceSession.token_hash == hash_token(raw)))
        now = datetime.now(timezone.utc)
        if session is None or session.revoked_at is not None or _as_utc(session.expires_at) <= now:
            return None
        user = db.get(WorkspaceUser, session.user_id)
        workspace = db.get(Workspace, session.workspace_id)
        membership = db.scalar(select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == session.workspace_id,
            WorkspaceMembership.user_id == session.user_id, WorkspaceMembership.status == "active"))
        if user is None or not user.is_active or workspace is None or not workspace.is_active or membership is None:
            return None
        return {"session_id": session.id, "user_id": user.id, "workspace_id": session.workspace_id,
                "role": membership.role, "display_name": user.display_name}
    finally:
        db.close()

@ws_router.websocket("/ws/workspace/presence")
async def presence_socket(websocket: WebSocket):
    origin = websocket.headers.get("origin")
    expected = urlparse(settings.dashboard_url)
    if not origin:
        await websocket.close(code=1008); return
    actual = urlparse(origin)
    if (actual.scheme, actual.netloc) != (expected.scheme, expected.netloc):
        await websocket.close(code=1008); return
    identity = await asyncio.to_thread(_ws_identity, websocket)
    if identity is None:
        await websocket.close(code=4401); return
    await websocket.accept()
    redis_client = aioredis.Redis.from_url(settings.redis_url, decode_responses=True)
    presence_key = f"workspace:{identity['workspace_id']}:presence"
    users_key = f"{presence_key}:users"
    connection_id = secrets.token_urlsafe(18)
    async def heartbeat():
        expiry = time.time() + max(30, min(settings.workspace_presence_ttl_seconds, 180))
        async with redis_client.pipeline(transaction=True) as pipe:
            pipe.zadd(presence_key, {connection_id: expiry})
            pipe.hset(users_key, connection_id, identity["user_id"])
            pipe.expire(presence_key, 300); pipe.expire(users_key, 300)
            await pipe.execute()
    try:
        await heartbeat()
        await websocket.send_json({"type": "presence_connected"})
        while True:
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=20)
            except asyncio.TimeoutError:
                pass
            await heartbeat()
            await websocket.send_json({"type": "heartbeat"})
    except (WebSocketDisconnect, asyncio.CancelledError):
        pass
    except Exception:
        try: await websocket.close(code=1011)
        except Exception: pass
    finally:
        try:
            async with redis_client.pipeline(transaction=True) as pipe:
                pipe.zrem(presence_key, connection_id); pipe.hdel(users_key, connection_id)
                await pipe.execute()
            await redis_client.aclose()
        except Exception: pass


@ws_router.websocket("/ws/workspace/chat/{channel_id}")
async def chat_socket(websocket: WebSocket, channel_id: int):
    origin = websocket.headers.get("origin")
    expected = urlparse(settings.dashboard_url)
    if not origin:
        await websocket.close(code=1008); return
    actual = urlparse(origin)
    if (actual.scheme, actual.netloc) != (expected.scheme, expected.netloc):
        await websocket.close(code=1008); return
    identity = await asyncio.to_thread(_ws_identity, websocket)
    if identity is None:
        await websocket.close(code=4401); return
    from app.database.session import SessionLocal
    db = SessionLocal()
    try:
        channel = db.get(WorkspaceChatChannel, channel_id)
        if channel is None or channel.workspace_id != identity["workspace_id"] or channel.archived_at is not None:
            await websocket.close(code=4404); return
        if channel.channel_type != "public" and db.scalar(select(WorkspaceChatChannelMember.id).where(
            WorkspaceChatChannelMember.channel_id == channel.id,
            WorkspaceChatChannelMember.user_id == identity["user_id"])) is None:
            await websocket.close(code=4404); return
    finally:
        db.close()
    await websocket.accept()
    redis_client = aioredis.Redis.from_url(settings.redis_url, decode_responses=True)
    pubsub = redis_client.pubsub()
    topic = f"workspace:{identity['workspace_id']}:chat:{channel_id}"
    presence_key = f"workspace:{identity['workspace_id']}:presence"
    connection_id = secrets.token_urlsafe(18)
    users_key = f"{presence_key}:users"
    async def mark_online():
        expiry = time.time() + max(30, min(settings.workspace_presence_ttl_seconds, 180))
        async with redis_client.pipeline(transaction=True) as pipe:
            pipe.zadd(presence_key, {connection_id: expiry})
            pipe.hset(users_key, connection_id, identity["user_id"])
            pipe.expire(presence_key, 300); pipe.expire(users_key, 300)
            await pipe.execute()
    async def mark_offline():
        async with redis_client.pipeline(transaction=True) as pipe:
            pipe.zrem(presence_key, connection_id); pipe.hdel(users_key, connection_id)
            await pipe.execute()
    try:
        await pubsub.subscribe(topic)
        await mark_online()
        await websocket.send_json({"type": "connected", "channel_id": channel_id})
        while True:
            receive_task = asyncio.create_task(websocket.receive_text())
            redis_task = asyncio.create_task(pubsub.get_message(ignore_subscribe_messages=True, timeout=20.0))
            done, pending = await asyncio.wait({receive_task, redis_task}, timeout=20.0,
                return_when=asyncio.FIRST_COMPLETED)
            for task in pending: task.cancel()
            if not done:
                await mark_online(); await websocket.send_json({"type": "heartbeat"}); continue
            for task in done:
                value = task.result()
                if task is receive_task:
                    try: payload = json.loads(value)
                    except Exception: payload = {}
                    if payload.get("type") == "heartbeat":
                        await mark_online(); await websocket.send_json({"type": "heartbeat"})
                elif value and value.get("type") == "message":
                    await websocket.send_text(value["data"])
    except (WebSocketDisconnect, asyncio.CancelledError):
        pass
    except Exception:
        try: await websocket.close(code=1011)
        except Exception: pass
    finally:
        try: await mark_offline(); await pubsub.unsubscribe(topic); await pubsub.aclose(); await redis_client.aclose()
        except Exception: pass
