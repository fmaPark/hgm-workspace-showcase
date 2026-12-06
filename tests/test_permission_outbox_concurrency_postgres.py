"""권한 동기화 아웃박스의 실제 PostgreSQL 동시 INSERT 통합 테스트.

pending job이 없으면 SELECT ... FOR UPDATE가 잠글 행이 없어 두 트랜잭션이 모두 "없음"으로
판단하고 INSERT한다. 부분 unique index를 arbiter로 삼는 ON CONFLICT가 아니면 뒤늦게
INSERT하는 쪽이 IntegrityError로 끝나면서 같은 트랜잭션의 권한 세트 변경과 이력까지 되돌린다.

같은 사용자에게 영향을 주면서 사용자 행 잠금을 거치지 않는 두 변경이라야 이 경합이 드러난다.
역할 부여 경로는 grant_roles가 대상 사용자 행을 FOR NO KEY UPDATE로 먼저 잠가 이미
직렬화되므로, 서로 다른 권한 세트를 동시에 수정하는 경로로 재현한다.
"""
import threading

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from core.persistence.models import (
    Permission,
    PermissionChangeHistory,
    PermissionSet,
    PermissionSyncJob,
    Role,
    User,
)
from core.persistence.rbac_repo import PostgresRbacRepository
from core.services.rbac_triggers import update_permission_set_with_effects


@pytest.fixture()
def pg_schema_prefix() -> str:
    return "permission_outbox"


def _seed(engine):
    session = sessionmaker(bind=engine)()
    actor = User(username="actor", is_active=True, discord_id="o4001")
    member = User(username="member", is_active=True, discord_id="o4002")
    added_by_a = Permission(name="meeting:upload", description="회의 업로드", area="회의록")
    added_by_b = Permission(name="meeting:restore", description="회의 복원", area="회의록")
    set_a = PermissionSet(
        name="세트 A",
        description="A",
        permissions=[Permission(name="meeting:read", description="회의 조회", area="회의록")],
    )
    set_b = PermissionSet(
        name="세트 B",
        description="B",
        permissions=[Permission(name="meeting:delete", description="회의 삭제", area="회의록")],
    )
    # 한 사용자가 두 역할을 보유해 두 권한 세트 수정이 같은 사용자의 아웃박스로 모인다.
    member.roles.extend(
        [
            Role(name="본부-직무-팀장", description="역할 A", permission_sets=[set_a]),
            Role(name="본부-직무-팀원", description="역할 B", permission_sets=[set_b]),
        ]
    )
    session.add_all([actor, member, added_by_a, added_by_b])
    session.commit()
    ids = {
        "actor_id": actor.id,
        "member_id": member.id,
        "set_a_id": set_a.id,
        "set_b_id": set_b.id,
        "added_by_a_id": added_by_a.id,
        "added_by_b_id": added_by_b.id,
    }
    session.close()
    return ids


def _update_permission_set(session, *, permission_set_id, permission_ids, actor_id):
    update_permission_set_with_effects(
        session,
        repository=PostgresRbacRepository(session),
        permission_set_id=permission_set_id,
        values={"permission_ids": permission_ids},
        changed_by_id=actor_id,
    )


def test_concurrent_rbac_changes_do_not_enqueue_external_sync(pg_engine):
    """동시 HGM 권한 변경은 외부 동기화를 만들지 않고 모두 저장되어야 한다."""
    ids = _seed(pg_engine)
    Session = sessionmaker(bind=pg_engine)

    session_a = Session()
    _update_permission_set(
        session_a,
        permission_set_id=ids["set_a_id"],
        permission_ids=[ids["added_by_a_id"]],
        actor_id=ids["actor_id"],
    )

    results = {}
    b_started = threading.Event()
    b_finished = threading.Event()

    def tx_b():
        session_b = Session()
        try:
            b_started.set()
            _update_permission_set(
                session_b,
                permission_set_id=ids["set_b_id"],
                permission_ids=[ids["added_by_b_id"]],
                actor_id=ids["actor_id"],
            )
            session_b.commit()
            results["b"] = "committed"
        except BaseException as error:  # noqa: BLE001 - 테스트에서 그대로 다시 던진다
            session_b.rollback()
            results["b_exception"] = error
        finally:
            b_finished.set()
            session_b.close()

    thread_b = threading.Thread(target=tx_b)
    thread_b.start()
    try:
        assert b_started.wait(timeout=5), "B가 시작하지 못했다"
        assert b_finished.wait(timeout=5), "독립적인 HGM 권한 변경이 외부 아웃박스를 기다렸다"
        session_a.commit()
    finally:
        if session_a.in_transaction():
            session_a.rollback()
        session_a.close()
        thread_b.join(timeout=10)

    assert not thread_b.is_alive(), "B transaction이 A commit 이후에도 끝나지 않았다"
    if "b_exception" in results:
        raise results["b_exception"]
    assert results["b"] == "committed"

    verify = Session()
    try:
        jobs = verify.execute(
            select(PermissionSyncJob).where(
                PermissionSyncJob.user_id == ids["member_id"],
            )
        ).scalars().all()
        assert jobs == []
        assert [permission.name for permission in verify.get(PermissionSet, ids["set_a_id"]).permissions] == [
            "meeting:upload"
        ]
        assert [permission.name for permission in verify.get(PermissionSet, ids["set_b_id"]).permissions] == [
            "meeting:restore"
        ], "동시 변경이 뒤 트랜잭션의 권한 세트 수정을 롤백시켰다"
        assert verify.execute(
            select(func.count(PermissionChangeHistory.id)).where(
                PermissionChangeHistory.target_user_id == ids["member_id"]
            )
        ).scalar_one() == 2, "동시 변경이 뒤 트랜잭션의 이력을 롤백시켰다"
    finally:
        verify.close()
