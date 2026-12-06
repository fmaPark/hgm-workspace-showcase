from typing import Dict, Iterable, List, Set, Tuple

from sqlalchemy import select, union_all
from sqlalchemy.orm import Session

from core.persistence.models import (
    Permission,
    Role,
    permission_set_permissions,
    role_permission_sets,
    role_permissions,
    user_roles,
)


def role_ids_of_user(db: Session, user_id: int) -> Set[int]:
    return set(
        db.execute(select(user_roles.c.role_id).where(user_roles.c.user_id == user_id)).scalars()
    )


def role_names_of_user(db: Session, user_id: int) -> List[str]:
    return list(
        db.execute(
            select(Role.name)
            .join(user_roles, user_roles.c.role_id == Role.id)
            .where(user_roles.c.user_id == user_id)
            .order_by(Role.name)
        ).scalars()
    )


def role_names_of_users_bulk(
    db: Session, user_ids: Iterable[int]
) -> Dict[int, List[str]]:
    ids = list(dict.fromkeys(user_ids))
    result = {user_id: [] for user_id in ids}
    if not ids:
        return result
    for user_id, role_name in db.execute(
        select(user_roles.c.user_id, Role.name)
        .join(Role, Role.id == user_roles.c.role_id)
        .where(user_roles.c.user_id.in_(ids))
        .order_by(user_roles.c.user_id, Role.name)
    ):
        result[user_id].append(role_name)
    return result


def _permission_rows(user_ids: Iterable[int]):
    ids = list(set(user_ids))
    direct = (
        select(user_roles.c.user_id.label("user_id"), Permission.name.label("name"))
        .join(role_permissions, role_permissions.c.role_id == user_roles.c.role_id)
        .join(Permission, Permission.id == role_permissions.c.permission_id)
        .where(user_roles.c.user_id.in_(ids))
    )
    via_sets = (
        select(user_roles.c.user_id.label("user_id"), Permission.name.label("name"))
        .join(role_permission_sets, role_permission_sets.c.role_id == user_roles.c.role_id)
        .join(
            permission_set_permissions,
            permission_set_permissions.c.permission_set_id
            == role_permission_sets.c.permission_set_id,
        )
        .join(Permission, Permission.id == permission_set_permissions.c.permission_id)
        .where(user_roles.c.user_id.in_(ids))
    )
    return union_all(direct, via_sets)


def effective_permission_names(db: Session, user_id: int) -> Set[str]:
    return effective_permission_names_bulk(db, [user_id]).get(user_id, set())


def effective_permission_names_bulk(
    db: Session, user_ids: Iterable[int]
) -> Dict[int, Set[str]]:
    ids = list(dict.fromkeys(user_ids))
    result = {user_id: set() for user_id in ids}
    if not ids:
        return result
    for user_id, name in db.execute(_permission_rows(ids)):
        result[user_id].add(name)
    return result


def permission_names_of_roles(db: Session, role_ids: Iterable[int]) -> Set[str]:
    ids = list(set(role_ids))
    if not ids:
        return set()
    direct = (
        select(Permission.name)
        .join(role_permissions, role_permissions.c.permission_id == Permission.id)
        .where(role_permissions.c.role_id.in_(ids))
    )
    via_sets = (
        select(Permission.name)
        .join(
            permission_set_permissions,
            permission_set_permissions.c.permission_id == Permission.id,
        )
        .join(
            role_permission_sets,
            role_permission_sets.c.permission_set_id
            == permission_set_permissions.c.permission_set_id,
        )
        .where(role_permission_sets.c.role_id.in_(ids))
    )
    return set(db.execute(union_all(direct, via_sets)).scalars())


def diff_permissions(before: Set[str], after: Set[str]) -> Tuple[List[str], List[str]]:
    return sorted(after - before), sorted(before - after)


def user_ids_holding_roles(db: Session, role_ids: Iterable[int]) -> List[int]:
    ids = list(set(role_ids))
    if not ids:
        return []
    return list(
        db.execute(
            select(user_roles.c.user_id)
            .where(user_roles.c.role_id.in_(ids))
            .distinct()
            .order_by(user_roles.c.user_id)
        ).scalars()
    )


def user_ids_affected_by_permission_set(db: Session, permission_set_id: int) -> List[int]:
    return list(
        db.execute(
            select(user_roles.c.user_id)
            .join(role_permission_sets, role_permission_sets.c.role_id == user_roles.c.role_id)
            .where(role_permission_sets.c.permission_set_id == permission_set_id)
            .distinct()
            .order_by(user_roles.c.user_id)
        ).scalars()
    )
