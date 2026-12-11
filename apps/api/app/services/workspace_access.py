from __future__ import annotations
from dataclasses import dataclass
from fastapi.params import Depends as DependsParam
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.v1.workspace_auth import WorkspacePrincipal
from app.database.models import Repository, WorkspaceRepositoryPermission

ROLE_RANK = {"viewer": 10, "reviewer": 20, "workspace_admin": 30, "owner": 40}

def require_role(principal: WorkspacePrincipal, *roles: str) -> None:
    if principal.membership.role not in set(roles):
        raise HTTPException(status_code=403, detail="Your workspace role does not allow this action.")

def accessible_repositories(db: Session, principal: WorkspacePrincipal, minimum: str = "read") -> list[Repository]:
    if isinstance(principal, DependsParam):
        return db.scalars(select(Repository).order_by(Repository.full_name)).all()
    if principal.membership.role in {"owner", "workspace_admin"}:
        return db.scalars(select(Repository).order_by(Repository.full_name)).all()
    levels = {"read": ["read", "write", "admin"], "write": ["write", "admin"], "admin": ["admin"]}
    rows = db.scalars(
        select(Repository)
        .join(WorkspaceRepositoryPermission, WorkspaceRepositoryPermission.repository_id == Repository.id)
        .where(
            WorkspaceRepositoryPermission.workspace_id == principal.workspace.id,
            WorkspaceRepositoryPermission.user_id == principal.user.id,
            WorkspaceRepositoryPermission.access_level.in_(levels[minimum]),
        ).order_by(Repository.full_name)
    ).all()
    return rows

def accessible_repository_names(db: Session, principal: WorkspacePrincipal, minimum: str = "read") -> list[str] | None:
    if isinstance(principal, DependsParam):
        return None
    return [repo.full_name for repo in accessible_repositories(db, principal, minimum)]
def require_repository_access(db: Session, principal: WorkspacePrincipal, repository_id: int, minimum: str = "read") -> Repository:
    repo = db.get(Repository, repository_id)
    if repo is None:
        raise HTTPException(status_code=404, detail="Repository not found.")
    if principal.membership.role in {"owner", "workspace_admin"}:
        return repo
    access = db.scalar(select(WorkspaceRepositoryPermission.id).where(
        WorkspaceRepositoryPermission.workspace_id == principal.workspace.id,
        WorkspaceRepositoryPermission.user_id == principal.user.id,
        WorkspaceRepositoryPermission.repository_id == repository_id,
        WorkspaceRepositoryPermission.access_level.in_({"read": ["read", "write", "admin"], "write": ["write", "admin"], "admin": ["admin"]}[minimum]),
    ))
    if access is None:
        raise HTTPException(status_code=404, detail="Repository not found.")
    return repo
