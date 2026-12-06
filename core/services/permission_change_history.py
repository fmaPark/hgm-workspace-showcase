from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import insert
from sqlalchemy.orm import Session

from core.persistence.models import PermissionChangeHistory, PermissionSet, User


def _username(db: Session, user_id: Optional[int]) -> Optional[str]:
    user = db.get(User, user_id) if user_id is not None else None
    return user.username if user else None


def record_permission_change(
    db: Session,
    *,
    change_type: str,
    role_name_snapshot: str,
    reason: str,
    target_user_id: Optional[int] = None,
    changed_by_id: Optional[int] = None,
    role_id: Optional[int] = None,
    permission_set_id: Optional[int] = None,
    permission_set_name_snapshot: Optional[str] = None,
    before_roles: Optional[List[str]] = None,
    after_roles: Optional[List[str]] = None,
    added_permissions: Optional[List[str]] = None,
    removed_permissions: Optional[List[str]] = None,
    affected_role_ids: Optional[List[int]] = None,
    affected_role_name_snapshots: Optional[List[str]] = None,
    platform: str = "Hgm",
) -> PermissionChangeHistory:
    if permission_set_id is not None and permission_set_name_snapshot is None:
        permission_set = db.get(PermissionSet, permission_set_id)
        permission_set_name_snapshot = permission_set.name if permission_set else None
    history = PermissionChangeHistory(
        change_type=change_type,
        target_user_id=target_user_id,
        target_user_name_snapshot=_username(db, target_user_id),
        changed_by_id=changed_by_id,
        changed_by_name_snapshot=_username(db, changed_by_id),
        role_id=role_id,
        role_name_snapshot=role_name_snapshot,
        permission_set_id=permission_set_id,
        permission_set_name_snapshot=permission_set_name_snapshot,
        before_roles=before_roles,
        after_roles=after_roles,
        added_permissions=added_permissions,
        removed_permissions=removed_permissions,
        affected_role_ids=affected_role_ids,
        affected_role_name_snapshots=affected_role_name_snapshots,
        reason=reason,
        platform=platform,
    )
    db.add(history)
    return history


def record_permission_changes_bulk(db: Session, rows: Iterable[Dict[str, Any]]) -> None:
    values = list(rows)
    if values:
        db.execute(insert(PermissionChangeHistory), values)
