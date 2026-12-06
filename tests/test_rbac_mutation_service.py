from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, insert, select
from sqlalchemy.orm import sessionmaker

from core.persistence.models import (
    Base,
    DiscordSyncJob,
    MemberStatus,
    Permission,
    PermissionChangeHistory,
    PermissionSet,
    PermissionSyncJob,
    Role,
    User,
    UserRoleExclusion,
    role_permission_sets,
    user_roles,
)
from core.persistence.rbac_repo import PostgresRbacRepository
from core.services import rbac_triggers
from core.services.permission_resolution import effective_permission_names
from core.services.rbac_mutation_service import RbacMutationService
from core.services.rbac_service import (
    PermissionSetDeleteConflictError,
    RoleDeleteConflictError,
)


@pytest.fixture
def ctx():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    actor = User(username="actor")
    members = [
        User(username="first", member_status=MemberStatus.REGULAR),
        User(username="second", member_status=MemberStatus.REGULAR),
    ]
    read = Permission(name="meeting:read", area="회의록")
    edit = Permission(name="meeting:edit_summary", area="회의록")
    permission_set = PermissionSet(
        name="회의 관리", description="회의 관리", permissions=[read, edit]
    )
    role = Role(name="회의 담당", description="회의 담당", permission_sets=[permission_set])
    db.add_all([actor, *members, role])
    db.commit()
    repository = PostgresRbacRepository(db)
    context = SimpleNamespace(
        db=db,
        service=RbacMutationService(db, repository),
        repository=repository,
        actor_id=actor.id,
        member_ids=[member.id for member in members],
        role_id=role.id,
        permission_set_id=permission_set.id,
        read_id=read.id,
        edit_id=edit.id,
    )
    db.rollback()
    try:
        yield context
    finally:
        db.close()
        engine.dispose()


def _seed_membership_state(ctx, *, revoke):
    if revoke:
        ctx.db.execute(
            insert(user_roles),
            [
                {
                    "user_id": user_id,
                    "role_id": ctx.role_id,
                    "source": "AUTO",
                    "granted_by_id": ctx.actor_id,
                }
                for user_id in ctx.member_ids
            ],
        )
    else:
        ctx.db.add_all(
            UserRoleExclusion(
                user_id=user_id,
                role_id=ctx.role_id,
                excluded_by_id=ctx.actor_id,
            )
            for user_id in ctx.member_ids
        )
    ctx.db.commit()


def _assert_no_external_jobs(db):
    assert db.query(PermissionSyncJob).count() == 0
    assert db.query(DiscordSyncJob).count() == 0


def _fail_after_history_write(monkeypatch, *, fail_on_call):
    record = rbac_triggers.record_permission_change
    calls = []

    def record_then_fail(db, **values):
        history = record(db, **values)
        db.flush()
        calls.append(values)
        if len(calls) == fail_on_call:
            raise RuntimeError("history write failed")
        return history

    monkeypatch.setattr(rbac_triggers, "record_permission_change", record_then_fail)
    return calls


@pytest.mark.parametrize("revoke", [False, True], ids=["grant", "revoke-auto"])
def test_membership_mutation_commits_memberships_exclusions_and_history(ctx, revoke):
    _seed_membership_state(ctx, revoke=revoke)

    outcomes = ctx.service.change_role_memberships(
        user_ids=ctx.member_ids,
        role_id=ctx.role_id,
        changed_by_id=ctx.actor_id,
        revoke=revoke,
    )

    assert [outcome.outcome for outcome in outcomes] == [
        "REVOKED" if revoke else "GRANTED"
    ] * 2
    # A subsequent caller rollback must not undo a successful service mutation.
    ctx.db.rollback()
    for user_id in ctx.member_ids:
        assert ctx.repository.held_role_ids(user_id) == (
            {} if revoke else {ctx.role_id: "MANUAL"}
        )
        assert effective_permission_names(ctx.db, user_id) == (
            set() if revoke else {"meeting:read", "meeting:edit_summary"}
        )
    exclusions = ctx.db.query(UserRoleExclusion).all()
    assert {row.user_id for row in exclusions} == (set(ctx.member_ids) if revoke else set())
    histories = ctx.db.query(PermissionChangeHistory).order_by(PermissionChangeHistory.id).all()
    assert [row.target_user_id for row in histories] == ctx.member_ids
    for history in histories:
        assert history.change_type == ("ROLE_REVOKED" if revoke else "ROLE_GRANTED")
        assert history.changed_by_id == ctx.actor_id
        assert history.role_name_snapshot == "회의 담당"
        assert history.added_permissions == ([] if revoke else ["meeting:edit_summary", "meeting:read"])
        assert history.removed_permissions == (["meeting:edit_summary", "meeting:read"] if revoke else [])
    _assert_no_external_jobs(ctx.db)


@pytest.mark.parametrize("revoke", [False, True], ids=["grant", "revoke-auto"])
def test_membership_history_failure_rolls_back_entire_batch(ctx, monkeypatch, revoke):
    _seed_membership_state(ctx, revoke=revoke)
    calls = _fail_after_history_write(monkeypatch, fail_on_call=2)

    with pytest.raises(RuntimeError, match="history write failed"):
        ctx.service.change_role_memberships(
            user_ids=ctx.member_ids,
            role_id=ctx.role_id,
            changed_by_id=ctx.actor_id,
            revoke=revoke,
        )

    assert len(calls) == 2
    assert not ctx.db.in_transaction()
    # Do not call rollback here: the service must have restored the full batch.
    for user_id in ctx.member_ids:
        assert ctx.repository.held_role_ids(user_id) == (
            {ctx.role_id: "AUTO"} if revoke else {}
        )
    exclusions = ctx.db.query(UserRoleExclusion).all()
    assert {row.user_id for row in exclusions} == (set() if revoke else set(ctx.member_ids))
    assert ctx.db.query(PermissionChangeHistory).count() == 0
    _assert_no_external_jobs(ctx.db)


@pytest.mark.parametrize("target", ["role", "permission-set"])
def test_delete_conflict_rolls_back_tentative_history(ctx, target):
    _seed_membership_state(ctx, revoke=True)
    error_type = RoleDeleteConflictError if target == "role" else PermissionSetDeleteConflictError

    with pytest.raises(error_type) as error:
        if target == "role":
            ctx.service.delete_role(ctx.role_id, changed_by_id=ctx.actor_id)
        else:
            ctx.service.delete_permission_set(ctx.permission_set_id, changed_by_id=ctx.actor_id)

    assert error.value.status_code == 409
    if target == "role":
        assert error.value.member_count == 2
    else:
        assert error.value.role_count == 1
    assert not ctx.db.in_transaction()
    assert ctx.db.get(Role, ctx.role_id) is not None
    assert ctx.db.get(PermissionSet, ctx.permission_set_id) is not None
    assert ctx.repository.held_role_ids(ctx.member_ids[0]) == {ctx.role_id: "AUTO"}
    assert ctx.db.query(PermissionChangeHistory).count() == 0
    _assert_no_external_jobs(ctx.db)


def test_role_creation_history_failure_rolls_back_role_and_permission_links(ctx, monkeypatch):
    calls = _fail_after_history_write(monkeypatch, fail_on_call=1)

    with pytest.raises(RuntimeError, match="history write failed"):
        ctx.service.create_role(
            values={
                "name": "새 회의 담당",
                "description": "새 역할",
                "department_id": None,
                "job_function_id": None,
                "position_id": None,
                "permission_set_ids": [ctx.permission_set_id],
                "meeting_scope": "ASSIGNED",
            },
            changed_by_id=ctx.actor_id,
        )

    assert len(calls) == 1
    assert not ctx.db.in_transaction()
    assert ctx.db.query(Role).filter_by(name="새 회의 담당").count() == 0
    assert ctx.db.execute(select(role_permission_sets)).all() == [
        (ctx.role_id, ctx.permission_set_id)
    ]
    assert ctx.db.query(PermissionChangeHistory).count() == 0
    _assert_no_external_jobs(ctx.db)


def test_permission_set_history_failure_preserves_permissions_and_member_effects(ctx, monkeypatch):
    _seed_membership_state(ctx, revoke=True)
    calls = _fail_after_history_write(monkeypatch, fail_on_call=2)

    with pytest.raises(RuntimeError, match="history write failed"):
        ctx.service.update_permission_set(
            ctx.permission_set_id,
            values={"name": "조회 전용", "permission_ids": [ctx.read_id]},
            changed_by_id=ctx.actor_id,
        )

    assert len(calls) == 2
    assert not ctx.db.in_transaction()
    item = ctx.repository.get_permission_set(ctx.permission_set_id)
    assert item.name == "회의 관리"
    assert set(item.permission_ids) == {ctx.read_id, ctx.edit_id}
    for user_id in ctx.member_ids:
        assert effective_permission_names(ctx.db, user_id) == {
            "meeting:read", "meeting:edit_summary"
        }
    assert ctx.db.query(PermissionChangeHistory).count() == 0
    _assert_no_external_jobs(ctx.db)
