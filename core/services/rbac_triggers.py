from typing import List

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.persistence.models import Role, role_permission_sets, user_roles
from core.repositories import RbacRepository
from core.services.rbac_service import RbacService, RbacServiceError
from core.services.permission_change_history import record_permission_change
from core.services.permission_resolution import (
    diff_permissions,
    effective_permission_names,
    effective_permission_names_bulk,
    permission_names_of_roles,
    role_names_of_user,
    role_names_of_users_bulk,
    user_ids_affected_by_permission_set,
    user_ids_holding_roles,
)
from core.services.role_auto_matching import sync_role_holders


def change_role_memberships(
    db: Session,
    *,
    repository: RbacRepository,
    user_ids: List[int],
    role_id: int,
    changed_by_id: int,
    revoke: bool,
):
    role = db.execute(
        select(Role).where(Role.id == role_id).with_for_update(read=True)
    ).scalar_one_or_none()
    if role is None:
        return None
    if role.is_system:
        raise RbacServiceError("시스템 역할은 회원을 변경할 수 없습니다.")
    held_sources = {
        user_id: repository.held_role_ids(user_id).get(role_id)
        for user_id in sorted(set(user_ids))
    }
    before = {
        user_id: (role_names_of_user(db, user_id), effective_permission_names(db, user_id))
        for user_id in user_ids
    }
    if revoke:
        outcomes = repository.revoke_roles(user_ids=user_ids, role_id=role_id, commit=False)
        repository.add_role_exclusions(
            user_ids=[
                outcome.user_id
                for outcome in outcomes
                if outcome.outcome == "REVOKED" and held_sources.get(outcome.user_id) == "AUTO"
            ],
            role_id=role_id,
            excluded_by_id=changed_by_id,
            commit=False,
        )
    else:
        outcomes = repository.grant_roles(
            user_ids=user_ids,
            role_id=role_id,
            source="MANUAL",
            granted_by_id=changed_by_id,
            commit=False,
        )
        repository.remove_role_exclusions(
            user_ids=[outcome.user_id for outcome in outcomes if outcome.outcome == "GRANTED"],
            role_id=role_id,
            commit=False,
        )
    db.flush()
    expected = "REVOKED" if revoke else "GRANTED"
    for outcome in outcomes:
        if outcome.outcome != expected:
            continue
        user_id = outcome.user_id
        before_roles, before_permissions = before[user_id]
        after_roles = role_names_of_user(db, user_id)
        after_permissions = effective_permission_names(db, user_id)
        added, removed = diff_permissions(before_permissions, after_permissions)
        record_permission_change(
            db,
            change_type="ROLE_REVOKED" if revoke else "ROLE_GRANTED",
            target_user_id=user_id,
            changed_by_id=changed_by_id,
            role_id=role.id,
            role_name_snapshot=role.name,
            before_roles=before_roles,
            after_roles=after_roles,
            added_permissions=added,
            removed_permissions=removed,
            reason="역할 회수" if revoke else "역할 부여",
        )
    db.flush()
    return outcomes


def _changed_result_user_ids(results) -> List[int]:
    return [
        result.user_id
        for result in results
        if result.granted_role_ids or result.revoked_role_ids
    ]


def create_role_with_effects(
    db: Session,
    *,
    repository: RbacRepository,
    values: dict,
    changed_by_id: int,
    sync_holders: bool = True,
):
    role = RbacService(repository).create_role(**values, commit=False)
    results = (
        sync_role_holders(
            db,
            role_id=role.id,
            changed_by_id=changed_by_id,
            reason="역할 생성",
            commit=False,
        )
        if sync_holders
        else []
    )
    changed_ids = _changed_result_user_ids(results)
    if not changed_ids:
        record_permission_change(
            db,
            change_type="ROLE_UPDATED",
            changed_by_id=changed_by_id,
            role_id=role.id,
            role_name_snapshot=role.name,
            before_roles=[],
            after_roles=[role.name],
            added_permissions=sorted(permission_names_of_roles(db, [role.id])),
            removed_permissions=[],
            reason="역할 생성",
        )
    db.flush()
    return repository.get_role_detail(role.id)


def update_role_with_effects(
    db: Session,
    *,
    repository: RbacRepository,
    role_id: int,
    values: dict,
    changed_by_id: int,
    sync_holders: bool = True,
):
    before_user_ids = user_ids_holding_roles(db, [role_id])
    before_permissions = effective_permission_names_bulk(db, before_user_ids)
    before_roles = role_names_of_users_bulk(db, before_user_ids)
    role = RbacService(repository).update_role(role_id, **values, commit=False)
    if role is None:
        return None
    results = (
        sync_role_holders(
            db,
            role_id=role_id,
            changed_by_id=changed_by_id,
            commit=False,
        )
        if sync_holders
        else []
    )
    after_user_ids = user_ids_holding_roles(db, [role_id])
    affected_ids = sorted(set(before_user_ids) | set(after_user_ids))
    after_permissions = effective_permission_names_bulk(db, affected_ids)
    after_roles = role_names_of_users_bulk(db, affected_ids)
    changed_ids = set(_changed_result_user_ids(results))
    history_count = 0
    for user_id in affected_ids:
        # sync_users_auto_roles가 AUTO 변동마다 이력을 이미 남기므로,
        # 역할 단위 권한 diff에서 같은 사건을 중복 기록하지 않는다.
        if user_id in changed_ids:
            continue
        added, removed = diff_permissions(
            before_permissions.get(user_id, set()),
            after_permissions.get(user_id, set()),
        )
        record_permission_change(
            db,
            change_type="ROLE_UPDATED",
            target_user_id=user_id,
            changed_by_id=changed_by_id,
            role_id=role.id,
            role_name_snapshot=role.name,
            before_roles=before_roles.get(user_id, []),
            after_roles=after_roles.get(user_id, []),
            added_permissions=added,
            removed_permissions=removed,
            reason="역할 수정",
        )
        changed_ids.add(user_id)
        history_count += 1
    if history_count == 0 and not changed_ids:
        record_permission_change(
            db,
            change_type="ROLE_UPDATED",
            changed_by_id=changed_by_id,
            role_id=role.id,
            role_name_snapshot=role.name,
            reason="역할 수정",
        )
    db.flush()
    return repository.get_role_detail(role.id)


def delete_role_with_history(
    db: Session,
    *,
    repository: RbacRepository,
    role_id: int,
    changed_by_id: int,
) -> bool:
    role = repository.get_role_detail(role_id)
    if role is None:
        return False
    record_permission_change(
        db,
        change_type="ROLE_DELETED",
        changed_by_id=changed_by_id,
        role_id=role.id,
        role_name_snapshot=role.name,
        before_roles=[role.name],
        after_roles=[],
        removed_permissions=sorted(permission_names_of_roles(db, [role.id])),
        reason="역할 삭제",
    )
    deleted = RbacService(repository).delete_role(role_id, commit=False)
    db.flush()
    return deleted


def create_permission_set_with_history(
    db: Session,
    *,
    repository: RbacRepository,
    values: dict,
    changed_by_id: int,
):
    item = RbacService(repository).create_permission_set(**values, commit=False)
    record_permission_change(
        db,
        change_type="PERMISSION_SET_CHANGED",
        changed_by_id=changed_by_id,
        role_name_snapshot="권한 세트",
        permission_set_id=item.id,
        permission_set_name_snapshot=item.name,
        added_permissions=[permission.name for permission in item.permissions],
        removed_permissions=[],
        reason="권한 세트 생성",
    )
    db.flush()
    return repository.get_permission_set(item.id)


def update_permission_set_with_effects(
    db: Session,
    *,
    repository: RbacRepository,
    permission_set_id: int,
    values: dict,
    changed_by_id: int,
):
    before_item = repository.get_permission_set(permission_set_id)
    if before_item is None:
        return None
    user_ids = user_ids_affected_by_permission_set(db, permission_set_id)
    affected_roles = db.execute(
        select(Role.id, Role.name)
        .join(user_roles, user_roles.c.role_id == Role.id)
        .join(role_permission_sets, role_permission_sets.c.role_id == Role.id)
        .where(role_permission_sets.c.permission_set_id == permission_set_id)
        .distinct()
        .order_by(Role.id)
    ).all()
    affected_role_ids = [role_id for role_id, _ in affected_roles]
    affected_role_names = [role_name for _, role_name in affected_roles]
    before_permissions = effective_permission_names_bulk(db, user_ids)
    before_roles = role_names_of_users_bulk(db, user_ids)
    item = RbacService(repository).update_permission_set(
        permission_set_id, **values, commit=False
    )
    db.flush()
    after_permissions = effective_permission_names_bulk(db, user_ids)
    after_roles = role_names_of_users_bulk(db, user_ids)
    history_count = 0
    for user_id in user_ids:
        added, removed = diff_permissions(
            before_permissions.get(user_id, set()), after_permissions.get(user_id, set())
        )
        record_permission_change(
            db,
            change_type="PERMISSION_SET_CHANGED",
            target_user_id=user_id,
            changed_by_id=changed_by_id,
            role_name_snapshot="권한 세트",
            permission_set_id=item.id,
            permission_set_name_snapshot=item.name,
            before_roles=before_roles[user_id],
            after_roles=after_roles.get(user_id, []),
            added_permissions=added,
            removed_permissions=removed,
            affected_role_ids=affected_role_ids,
            affected_role_name_snapshots=affected_role_names,
            reason="권한 세트 수정",
        )
        history_count += 1
    if history_count == 0:
        before_names = {permission.name for permission in before_item.permissions}
        after_names = {permission.name for permission in item.permissions}
        added, removed = diff_permissions(before_names, after_names)
        record_permission_change(
            db,
            change_type="PERMISSION_SET_CHANGED",
            changed_by_id=changed_by_id,
            role_name_snapshot="권한 세트",
            permission_set_id=item.id,
            permission_set_name_snapshot=item.name,
            added_permissions=added,
            removed_permissions=removed,
            affected_role_ids=affected_role_ids,
            affected_role_name_snapshots=affected_role_names,
            reason="권한 세트 수정",
        )
    db.flush()
    return repository.get_permission_set(item.id)


def delete_permission_set_with_history(
    db: Session,
    *,
    repository: RbacRepository,
    permission_set_id: int,
    changed_by_id: int,
) -> bool:
    item = repository.get_permission_set(permission_set_id)
    if item is None:
        return False
    record_permission_change(
        db,
        change_type="PERMISSION_SET_CHANGED",
        changed_by_id=changed_by_id,
        role_name_snapshot="권한 세트",
        permission_set_id=item.id,
        permission_set_name_snapshot=item.name,
        added_permissions=[],
        removed_permissions=[permission.name for permission in item.permissions],
        reason="권한 세트 삭제",
    )
    deleted = RbacService(repository).delete_permission_set(
        permission_set_id, commit=False
    )
    db.flush()
    return deleted
