from unittest.mock import MagicMock

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.persistence.models import (
    Base,
    Permission,
    PermissionChangeHistory,
    PermissionSyncJob,
    PermissionSet,
    Role,
    User,
)
from core.persistence.rbac_repo import PostgresRbacRepository
from core.services.permission_resolution import effective_permission_names
from core.services import rbac_triggers
from core.services.rbac_triggers import change_role_memberships, update_permission_set_with_effects


def test_permission_set_update_propagates_effective_permissions_and_history(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    actor = User(username="actor")
    member = User(username="member")
    read = Permission(name="meeting:read", area="회의록")
    write = Permission(name="meeting:edit_summary", area="회의록")
    permission_set = PermissionSet(
        name="회의 관리",
        description="회의 관리",
        permissions=[read, write],
    )
    role = Role(name="회의 담당", permission_sets=[permission_set])
    member.roles.append(role)
    session.add_all([actor, member])
    session.commit()
    per_user_role_lookup = MagicMock(
        side_effect=AssertionError("permission set updates must use the bulk role lookup")
    )
    monkeypatch.setattr(rbac_triggers, "role_names_of_user", per_user_role_lookup)

    updated = update_permission_set_with_effects(
        session,
        repository=PostgresRbacRepository(session),
        permission_set_id=permission_set.id,
        values={"permission_ids": [read.id]},
        changed_by_id=actor.id,
    )

    assert updated.permission_ids == [read.id]
    assert effective_permission_names(session, member.id) == {"meeting:read"}
    history = session.query(PermissionChangeHistory).filter_by(
        target_user_id=member.id
    ).one()
    assert history.removed_permissions == ["meeting:edit_summary"]
    assert history.permission_set_name_snapshot == "회의 관리"
    assert session.query(PermissionSyncJob).count() == 0
    per_user_role_lookup.assert_not_called()
    session.close()


def test_role_update_can_defer_holder_sync_and_uses_bulk_role_lookup(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    actor = User(username="actor")
    member = User(username="member")
    permission = Permission(name="approval:read", area="approval")
    permission_set = PermissionSet(
        name="approval reader",
        description="approval reader",
        permissions=[permission],
    )
    role = Role(
        name="regular members",
        description="regular members",
        permission_sets=[permission_set],
    )
    member.roles.append(role)
    session.add_all([actor, member])
    session.commit()
    synchronous_sync = MagicMock(
        side_effect=AssertionError("deferred updates must not synchronize holders inline")
    )
    per_user_role_lookup = MagicMock(
        side_effect=AssertionError("role updates must use the bulk role lookup")
    )
    monkeypatch.setattr(rbac_triggers, "sync_role_holders", synchronous_sync)
    monkeypatch.setattr(rbac_triggers, "role_names_of_user", per_user_role_lookup)

    updated = rbac_triggers.update_role_with_effects(
        session,
        repository=PostgresRbacRepository(session),
        role_id=role.id,
        values={
            "name": "all regular members",
            "description": "all regular members",
            "department_id": None,
            "job_function_id": None,
            "position_id": None,
            "member_status": "REGULAR",
            "permission_set_ids": [permission_set.id],
        },
        changed_by_id=actor.id,
        sync_holders=False,
    )

    assert updated.name == "all regular members"
    synchronous_sync.assert_not_called()
    per_user_role_lookup.assert_not_called()
    session.close()


def test_manual_hgm_role_grant_does_not_enqueue_external_permission_sync():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    actor = User(username="actor")
    member = User(username="member")
    permission = Permission(name="approval:read", area="approval")
    permission_set = PermissionSet(
        name="approval reader",
        description="approval reader",
        permissions=[permission],
    )
    role = Role(
        name="manual approval reader",
        description="manual HGM-only role",
        permission_sets=[permission_set],
    )
    session.add_all([actor, member, role])
    session.commit()

    change_role_memberships(
        session,
        repository=PostgresRbacRepository(session),
        user_ids=[member.id],
        role_id=role.id,
        changed_by_id=actor.id,
        revoke=False,
    )
    session.commit()

    assert effective_permission_names(session, member.id) == {"approval:read"}
    assert session.query(PermissionSyncJob).count() == 0
    session.close()
