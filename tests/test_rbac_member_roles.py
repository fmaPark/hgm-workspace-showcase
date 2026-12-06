import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.persistence.models import (
    Base,
    Department,
    DepartmentType,
    JobFunction,
    Position,
    Role,
    User,
    UserOrganizationAssignment,
    UserRoleExclusion,
    MemberStatus,
)
from core.persistence.rbac_repo import PostgresRbacRepository
from core.services.rbac_service import RbacServiceError
from core.services.rbac_triggers import change_role_memberships


def test_manual_grant_and_revoke_manage_exclusion_tombstone():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    actor = User(username="actor")
    user = User(username="member", is_active=True)
    role = Role(name="developer")
    session.add_all([actor, user, role])
    session.commit()
    repository = PostgresRbacRepository(session)

    granted = repository.grant_roles(
        user_ids=[user.id], role_id=role.id, source="MANUAL", granted_by_id=actor.id
    )
    assert granted[0].outcome == "GRANTED"
    assert repository.held_role_ids(user.id)[role.id] == "MANUAL"

    repository.revoke_roles(user_ids=[user.id], role_id=role.id)
    repository.add_role_exclusions(
        user_ids=[user.id], role_id=role.id, excluded_by_id=actor.id
    )
    assert session.query(UserRoleExclusion).one().role_id == role.id

    repository.remove_role_exclusions(user_ids=[user.id], role_id=role.id)
    assert session.query(UserRoleExclusion).count() == 0
    session.close()


def test_manual_role_cannot_be_granted_to_withdrawn_member():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    actor = User(username="actor")
    user = User(
        username="withdrawn",
        is_active=False,
        member_status=MemberStatus.WITHDRAWN,
    )
    role = Role(name="developer")
    session.add_all([actor, user, role])
    session.commit()

    outcome = PostgresRbacRepository(session).grant_roles(
        user_ids=[user.id],
        role_id=role.id,
        source="MANUAL",
        granted_by_id=actor.id,
    )[0]

    assert outcome.outcome == "SKIPPED_INACTIVE"
    assert PostgresRbacRepository(session).held_role_ids(user.id) == {}
    session.close()


def test_manual_grant_reloads_withdrawn_status_from_database():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    setup = Session()
    actor = User(username="actor")
    user = User(
        username="member",
        is_active=True,
        member_status=MemberStatus.REGULAR,
    )
    role = Role(name="developer")
    setup.add_all([actor, user, role])
    setup.commit()
    ids = actor.id, user.id, role.id
    setup.close()

    stale_session = Session()
    stale_user = stale_session.get(User, ids[1])
    assert stale_user.member_status == MemberStatus.REGULAR

    withdrawing_session = Session()
    withdrawing_user = withdrawing_session.get(User, ids[1])
    withdrawing_user.member_status = MemberStatus.WITHDRAWN
    withdrawing_user.is_active = False
    withdrawing_session.commit()
    withdrawing_session.close()

    outcome = PostgresRbacRepository(stale_session).grant_roles(
        user_ids=[ids[1]],
        role_id=ids[2],
        source="MANUAL",
        granted_by_id=ids[0],
    )[0]

    assert outcome.outcome == "SKIPPED_INACTIVE"
    assert stale_user.member_status == MemberStatus.WITHDRAWN
    assert PostgresRbacRepository(stale_session).held_role_ids(ids[1]) == {}
    stale_session.close()


def test_role_members_include_all_assignments_and_stable_descending_order():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    department = Department(name="개발팀", type=DepartmentType.TEAM)
    job = JobFunction(name="개발")
    position = Position(name="팀원", level=3)
    role = Role(name="개발 역할")
    first = User(username="alice", is_active=True)
    second = User(username="zoe", is_active=True)
    session.add_all([department, job, position, role, first, second])
    session.flush()
    assignment = UserOrganizationAssignment(
        user_id=first.id,
        department_id=department.id,
        job_function_id=job.id,
        position_id=position.id,
    )
    first.primary_assignment = assignment
    first.roles.append(role)
    second.roles.append(role)
    session.add(assignment)
    session.flush()

    items = PostgresRbacRepository(session).list_role_members(role.id, page=1, limit=10)["items"]
    assert [item.username for item in items] == ["zoe", "alice"]
    assert items[1].organization_assignments[0].department_name == "개발팀"
    assert items[1].organization_assignments[0].is_primary is True
    session.close()


def test_system_role_membership_change_is_rejected():
    """카탈로그에 노출해도 시스템 역할의 회원 부여·회수는 여전히 막혀야 한다."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    actor = User(username="actor")
    member = User(username="member", is_active=True)
    role = Role(name="user", is_system=True)
    session.add_all([actor, member, role])
    session.commit()
    repository = PostgresRbacRepository(session)

    for revoke in (False, True):
        with pytest.raises(RbacServiceError) as error:
            change_role_memberships(
                session,
                repository=repository,
                user_ids=[member.id],
                role_id=role.id,
                changed_by_id=actor.id,
                revoke=revoke,
            )
        assert "시스템 역할" in str(error.value)

    assert repository.held_role_ids(member.id) == {}
    session.close()
