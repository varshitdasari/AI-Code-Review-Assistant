from __future__ import annotations

import json
from datetime import timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.v1.workspace_auth import WorkspacePrincipal, get_workspace_principal, get_db, _require_csrf, _audit
from app.database.models import (Repository, WorkspaceMembership, WorkspaceRepositoryPermission,
    WorkspaceUser, WorkspaceAuditLog)
from app.services.workspace_access import accessible_repositories, require_role

router = APIRouter(prefix="/api/v1/workspace", tags=["workspace access control"])

class RoleUpdate(BaseModel):
    role: str = Field(pattern="^(workspace_admin|reviewer|viewer)$")

class RepositoryGrant(BaseModel):
    user_id: int = Field(gt=0)
    repository_id: int = Field(gt=0)
    access_level: str = Field(pattern="^(read|write|admin)$")

@router.get("/access/me")
def my_access(principal: WorkspacePrincipal = Depends(get_workspace_principal)) -> dict:
    repos = accessible_repositories(principal.db, principal)
    return {"workspace_id": principal.workspace.id, "role": principal.membership.role,
            "repositories": [{"id": r.id, "full_name": r.full_name} for r in repos]}

@router.patch("/members/{user_id}/role")
def update_member_role(user_id: int, payload: RoleUpdate, request: Request,
                       principal: WorkspacePrincipal = Depends(get_workspace_principal),
                       db: Session = Depends(get_db)) -> dict:
    _require_csrf(request, principal)
    require_role(principal, "owner", "workspace_admin")
    membership = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == principal.workspace.id,
        WorkspaceMembership.user_id == user_id,
    ).with_for_update())
    if membership is None:
        raise HTTPException(status_code=404, detail="Workspace member not found.")
    if membership.role == "owner":
        raise HTTPException(status_code=403, detail="The workspace owner role cannot be changed here.")
    if principal.membership.role == "workspace_admin" and membership.role == "workspace_admin":
        raise HTTPException(status_code=403, detail="Only the owner can modify another administrator.")
    if principal.membership.role == "workspace_admin" and payload.role == "workspace_admin":
        raise HTTPException(status_code=403, detail="Only the owner can appoint administrators.")
    old_role = membership.role
    membership.role = payload.role
    _audit(db, principal.workspace.id, "member.role_changed", actor_user_id=principal.user.id,
           target_type="user", target_id=user_id, details={"from": old_role, "to": payload.role})
    db.commit()
    return {"status": "updated", "user_id": user_id, "role": payload.role}

@router.put("/repository-permissions")
def grant_repository(payload: RepositoryGrant, request: Request,
                     principal: WorkspacePrincipal = Depends(get_workspace_principal),
                     db: Session = Depends(get_db)) -> dict:
    _require_csrf(request, principal)
    require_role(principal, "owner", "workspace_admin")
    member = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == principal.workspace.id,
        WorkspaceMembership.user_id == payload.user_id,
        WorkspaceMembership.status == "active",
    ))
    repo = db.get(Repository, payload.repository_id)
    if member is None or repo is None:
        raise HTTPException(status_code=404, detail="Member or repository not found.")
    row = db.scalar(select(WorkspaceRepositoryPermission).where(
        WorkspaceRepositoryPermission.workspace_id == principal.workspace.id,
        WorkspaceRepositoryPermission.user_id == payload.user_id,
        WorkspaceRepositoryPermission.repository_id == payload.repository_id,
    ))
    if row is None:
        row = WorkspaceRepositoryPermission(workspace_id=principal.workspace.id,
            user_id=payload.user_id, repository_id=payload.repository_id, access_level=payload.access_level)
        db.add(row)
    else:
        row.access_level = payload.access_level
    _audit(db, principal.workspace.id, "repository.permission_granted", actor_user_id=principal.user.id,
           target_type="repository", target_id=repo.id,
           details={"user_id": payload.user_id, "access_level": payload.access_level})
    db.commit()
    return {"status": "granted", "user_id": payload.user_id, "repository": repo.full_name,
            "access_level": payload.access_level}

@router.delete("/repository-permissions/{user_id}/{repository_id}")
def revoke_repository(user_id: int, repository_id: int, request: Request,
                      principal: WorkspacePrincipal = Depends(get_workspace_principal),
                      db: Session = Depends(get_db)) -> dict:
    _require_csrf(request, principal)
    require_role(principal, "owner", "workspace_admin")
    row = db.scalar(select(WorkspaceRepositoryPermission).where(
        WorkspaceRepositoryPermission.workspace_id == principal.workspace.id,
        WorkspaceRepositoryPermission.user_id == user_id,
        WorkspaceRepositoryPermission.repository_id == repository_id,
    ))
    if row is None:
        raise HTTPException(status_code=404, detail="Repository permission not found.")
    db.delete(row)
    _audit(db, principal.workspace.id, "repository.permission_revoked", actor_user_id=principal.user.id,
           target_type="repository", target_id=repository_id, details={"user_id": user_id})
    db.commit()
    return {"status": "revoked"}

@router.get("/repository-permissions")
def list_repository_permissions(principal: WorkspacePrincipal = Depends(get_workspace_principal),
                                db: Session = Depends(get_db)) -> dict:
    require_role(principal, "owner", "workspace_admin")
    rows = db.execute(select(WorkspaceRepositoryPermission, WorkspaceUser, Repository)
        .join(WorkspaceUser, WorkspaceUser.id == WorkspaceRepositoryPermission.user_id)
        .join(Repository, Repository.id == WorkspaceRepositoryPermission.repository_id)
        .where(WorkspaceRepositoryPermission.workspace_id == principal.workspace.id)
        .order_by(Repository.full_name, WorkspaceUser.username)).all()
    return {"items": [{"user_id": p.user_id, "username": u.username, "repository_id": r.id,
                       "repository": r.full_name, "access_level": p.access_level} for p,u,r in rows]}


@router.get("/audit")
def list_workspace_audit(limit: int = 50, offset: int = 0,
                         principal: WorkspacePrincipal = Depends(get_workspace_principal),
                         db: Session = Depends(get_db)) -> dict:
    """Admin-only, read-only audit feed. Secrets and session tokens are never recorded here."""
    require_role(principal, "owner", "workspace_admin")
    limit = max(1, min(limit, 100))
    offset = max(0, min(offset, 10000))
    rows = db.execute(
        select(WorkspaceAuditLog, WorkspaceUser)
        .outerjoin(WorkspaceUser, WorkspaceUser.id == WorkspaceAuditLog.actor_user_id)
        .where(WorkspaceAuditLog.workspace_id == principal.workspace.id)
        .order_by(WorkspaceAuditLog.created_at.desc(), WorkspaceAuditLog.id.desc())
        .offset(offset).limit(limit)
    ).all()
    items = []
    for event, actor in rows:
        try:
            details = json.loads(event.details or "{}")
        except (TypeError, ValueError):
            details = {}
        items.append({
            "id": event.id,
            "action": event.action,
            "actor": actor.display_name if actor else "System",
            "target_type": event.target_type,
            "target_id": event.target_id,
            "details": details,
            "created_at": event.created_at.replace(tzinfo=timezone.utc).isoformat()
                if event.created_at.tzinfo is None else event.created_at.isoformat(),
        })
    return {"items": items, "limit": limit, "offset": offset}
