import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.persistence.models import (
    Base,
    Department,
    DepartmentType,
    JobFunction,
    MemberStatus,
    Permission,
    PermissionSet,
    Position,
    Role,
    User,
)
from core.persistence.rbac_repo import PostgresRbacRepository
from core.services.permission_resolution import effective_permission_names
from core.services.rbac_service import RbacService, RbacServiceError


def test_rbac_repository_and_service_crud():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    department = Department(name="개발팀", type=DepartmentType.TEAM)
    job_function = JobFunction(name="개발")
    position = Position(name="팀장", level=1)
    permission = Permission(name="meeting:read", area="회의록")
    permission_set = PermissionSet(name="회의 조회", description="회의 조회", permissions=[permission])
    session.add_all([department, job_function, position, permission_set])
    session.commit()
    repository = PostgresRbacRepository(session)
    service = RbacService(repository)

    role = service.create_role(
        name="개발팀-개발-팀장",
        description="개발팀 팀장",
        department_id=department.id,
        job_function_id=job_function.id,
        position_id=position.id,
        permission_set_ids=[permission_set.id],
        meeting_scope="ASSIGNED",
    )
    assert role.permission_set_names == ["회의 조회"]
    assert repository.list_roles()[0].name == "개발팀-개발-팀장"

    scopeless = service.create_role(
        name="전자결재 관리자",
        description="조직도와 무관한 수동 부여 전용 역할",
        department_id=None,
        job_function_id=None,
        position_id=None,
        permission_set_ids=[permission_set.id],
        meeting_scope="ASSIGNED",
    )
    assert (scopeless.department_id, scopeless.job_function_id, scopeless.position_id) == (None, None, None)

    assert service.delete_role(scopeless.id)
    assert service.delete_role(role.id)
    assert service.delete_permission_set(permission_set.id)
    session.close()


def test_role_member_status_scope_round_trips_and_participates_in_uniqueness():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    permission_set = PermissionSet(
        name="기본 접근",
        description="기본 접근",
        permissions=[Permission(name="meeting:read", area="회의록")],
    )
    department = Department(name="운영본부", type=DepartmentType.HEADQUARTERS)
    session.add_all([permission_set, department])
    session.commit()
    repository = PostgresRbacRepository(session)
    service = RbacService(repository)

    regular = service.create_role(
        name="정회원 역할",
        description="정회원 전용",
        department_id=None,
        job_function_id=None,
        position_id=None,
        member_status=MemberStatus.REGULAR,
        permission_set_ids=[permission_set.id],
        meeting_scope="ASSIGNED",
    )
    associate = service.create_role(
        name="부회원 역할",
        description="부회원 전용",
        department_id=None,
        job_function_id=None,
        position_id=None,
        member_status=MemberStatus.ASSOCIATE,
        permission_set_ids=[permission_set.id],
        meeting_scope="ASSIGNED",
    )
    organization_wide = service.create_role(
        name="운영본부 공통 역할",
        description="회원 상태와 무관한 운영본부 권한",
        department_id=department.id,
        job_function_id=None,
        position_id=None,
        member_status=None,
        permission_set_ids=[permission_set.id],
        meeting_scope="ASSIGNED",
    )
    regular_in_organization = service.create_role(
        name="운영본부 정회원 역할",
        description="운영본부 정회원 추가 권한",
        department_id=department.id,
        job_function_id=None,
        position_id=None,
        member_status=MemberStatus.REGULAR,
        permission_set_ids=[permission_set.id],
        meeting_scope="ASSIGNED",
    )

    assert regular.member_status == MemberStatus.REGULAR.value
    assert associate.member_status == MemberStatus.ASSOCIATE.value
    assert organization_wide.member_status is None
    assert regular_in_organization.member_status == MemberStatus.REGULAR.value
    assert {
        item.id for item in repository.list_roles(member_status=MemberStatus.REGULAR)
    } == {regular.id, regular_in_organization.id}
    with pytest.raises(RbacServiceError) as excinfo:
        service.create_role(
            name="다른 정회원 역할",
            description="중복 스코프",
            department_id=None,
            job_function_id=None,
            position_id=None,
            member_status=MemberStatus.REGULAR,
            permission_set_ids=[permission_set.id],
            meeting_scope="ASSIGNED",
        )
    assert excinfo.value.status_code == 409

    with pytest.raises(RbacServiceError) as withdrawn_error:
        service.create_role(
            name="탈퇴 역할",
            description="사용 불가 스코프",
            department_id=None,
            job_function_id=None,
            position_id=None,
            member_status=MemberStatus.WITHDRAWN,
            permission_set_ids=[permission_set.id],
            meeting_scope="ASSIGNED",
        )
    assert withdrawn_error.value.status_code == 400
    session.close()


def test_system_roles_stay_listed_but_remain_read_only():
    """시스템 역할은 카탈로그에 보이되 수정·삭제는 막혀야 한다.

    목록에서 감추면 사용자 관리에 뜨는 admin/user/pending이 역할 관리에는 없어
    두 화면이 어긋난다. 보호는 서비스 계층이 맡는다.
    """
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    department = Department(name="개발팀", type=DepartmentType.TEAM)
    job_function = JobFunction(name="개발")
    position = Position(name="팀장", level=1)
    permission = Permission(name="meeting:read", area="회의록")
    permission_set = PermissionSet(name="회의 조회", description="회의 조회", permissions=[permission])
    scoped_role = Role(
        name="개발팀-개발-팀장",
        description="개발팀 팀장",
        department=department,
        job_function=job_function,
        position=position,
    )
    system_role = Role(
        name="user",
        description="레거시 기본 역할",
        is_system=True,
        permissions=[permission],
    )
    session.add_all([department, job_function, position, permission_set, scoped_role, system_role])
    session.commit()
    repository = PostgresRbacRepository(session)
    service = RbacService(repository)

    listed = {role.name: role for role in repository.list_roles(include_system=True)}
    assert set(listed) == {"개발팀-개발-팀장", "user"}
    assert listed["user"].is_system is True
    assert listed["개발팀-개발-팀장"].is_system is False
    # 조직 범위가 없는 시스템 역할은 위계 정렬에서 맨 뒤로 간다.
    assert [role.name for role in repository.list_roles(include_system=True)] == ["개발팀-개발-팀장", "user"]
    assert [role.name for role in repository.list_roles()] == ["개발팀-개발-팀장"]

    with pytest.raises(RbacServiceError) as update_error:
        service.update_role(
            system_role.id,
            name="user",
            description="변경 시도",
            department_id=department.id,
            job_function_id=job_function.id,
            position_id=position.id,
            permission_set_ids=[permission_set.id],
        )
    assert "시스템 역할" in str(update_error.value)

    with pytest.raises(RbacServiceError) as delete_error:
        service.delete_role(system_role.id)
    assert "시스템 역할" in str(delete_error.value)

    # 상세 조회는 목록과 같은 행을 돌려줘야 목록에서 클릭한 화면이 열린다.
    detail = repository.get_role_detail(system_role.id)
    assert detail.is_system is True
    # 시스템 역할은 권한 세트가 아니라 직접 권한만 갖는다. 세트만 노출하면 권한 0으로 보인다.
    assert detail.permission_set_names == []
    assert detail.direct_permission_names == ["meeting:read"]
    session.close()


def test_legacy_direct_permissions_stay_visible_on_read_and_update():
    """권한 세트를 거치지 않는 직접 권한도 응답에 드러나야 한다.

    유효 권한 계산은 role_permissions를 계속 합치므로, 응답이 권한 세트만 보여주면
    관리 화면에는 권한이 없어 보이는 역할이 실제로는 회의 삭제까지 허용한다.
    """
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    department = Department(name="개발팀", type=DepartmentType.TEAM)
    job_function = JobFunction(name="개발")
    position = Position(name="팀장", level=1)
    legacy = Permission(name="meeting:delete", area="회의록")
    granted = Permission(name="meeting:read", area="회의록")
    permission_set = PermissionSet(name="회의 조회", description="회의 조회", permissions=[granted])
    role = Role(name="개발팀-개발-팀장", description="레거시 역할", permissions=[legacy])
    member = User(username="member", is_active=True)
    member.roles.append(role)
    session.add_all([department, job_function, position, permission_set, member])
    session.commit()
    repository = PostgresRbacRepository(session)
    service = RbacService(repository)

    detail = repository.get_role_detail(role.id)
    assert detail.direct_permission_names == ["meeting:delete"]
    assert detail.permission_set_names == []

    updated = service.update_role(
        role.id,
        name="개발팀-개발-팀장",
        description="권한 세트 연결",
        department_id=department.id,
        job_function_id=job_function.id,
        position_id=position.id,
        permission_set_ids=[permission_set.id],
    )

    # 수정은 직접 권한을 건드리지 않으므로, 수정 후에도 응답이 실제 유효 권한과 같아야 한다.
    assert updated.direct_permission_names == ["meeting:delete"]
    assert updated.permission_set_names == ["회의 조회"]
    exposed = set(updated.direct_permission_names) | {
        permission.name for permission in repository.get_permission_set(permission_set.id).permissions
    }
    assert exposed == effective_permission_names(session, member.id)
    session.close()


def test_list_roles_resolves_hierarchy_names_and_filters_by_subtree():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()

    company = Department(name="호기명가 막걸리", type=DepartmentType.COMPANY)
    session.add(company)
    session.flush()
    headquarters = Department(name="개발 본부", type=DepartmentType.HEADQUARTERS, parent_id=company.id)
    session.add(headquarters)
    session.flush()
    team = Department(name="쿼리도 슈팅", type=DepartmentType.TEAM, parent_id=headquarters.id)
    other_team = Department(name="세튼의 유적", type=DepartmentType.TEAM, parent_id=headquarters.id)
    session.add_all([team, other_team])
    session.flush()
    # 팀마다 같은 이름의 파트가 존재하는 것이 정상 조직 구조다.
    part = Department(name="기획", type=DepartmentType.PART, parent_id=team.id)
    other_part = Department(name="기획", type=DepartmentType.PART, parent_id=other_team.id)
    session.add_all([part, other_part])

    job_function = JobFunction(name="기획")
    position = Position(name="파트장", level=3)
    session.add_all([job_function, position])
    session.flush()

    part_role = Role(
        name="쿼리도-기획-파트장",
        department_id=part.id,
        job_function_id=job_function.id,
        position_id=position.id,
    )
    other_part_role = Role(
        name="세튼-기획-파트장",
        department_id=other_part.id,
        job_function_id=job_function.id,
        position_id=position.id,
    )
    session.add_all([part_role, other_part_role])
    session.commit()

    repository = PostgresRbacRepository(session)

    summary = next(role for role in repository.list_roles() if role.name == "쿼리도-기획-파트장")
    assert summary.department_name == "기획"
    assert summary.department_hq_name == "개발 본부"
    assert summary.department_team_name == "쿼리도 슈팅"
    assert summary.department_part_name == "기획"

    # 본부만 골라도 하위 팀·파트에 매인 역할이 모두 나와야 한다.
    assert {role.name for role in repository.list_roles(department_id=headquarters.id)} == {
        "쿼리도-기획-파트장",
        "세튼-기획-파트장",
    }
    # 동명 파트라도 id 가 다르면 서로 섞이지 않는다.
    assert [role.name for role in repository.list_roles(department_id=part.id)] == [
        "쿼리도-기획-파트장"
    ]
    assert [role.name for role in repository.list_roles(department_id=other_team.id)] == [
        "세튼-기획-파트장"
    ]


def test_role_summary_without_department_has_no_hierarchy_names():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add(Role(name="시스템 전용", is_system=True))
    session.commit()

    repository = PostgresRbacRepository(session)
    summary = repository.list_roles(include_system=True)[0]
    assert summary.department_hq_name is None
    assert summary.department_team_name is None
    assert summary.department_part_name is None


@pytest.fixture
def role_order_data():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()

    # 생성 순서와 이름순이 조직도 순서와 다르도록 구성한다.
    company = Department(name="회사", type=DepartmentType.COMPANY)
    headquarters_b = Department(name="가 본부", type=DepartmentType.HEADQUARTERS, parent=company, order_index=2)
    headquarters_a = Department(name="나 본부", type=DepartmentType.HEADQUARTERS, parent=company, order_index=1)
    session.add_all([company, headquarters_b, headquarters_a])
    session.flush()
    team_b = Department(name="가 팀", type=DepartmentType.TEAM, parent=headquarters_a, order_index=2)
    team_a = Department(name="나 팀", type=DepartmentType.TEAM, parent=headquarters_a, order_index=1)
    session.add_all([team_b, team_a])
    session.flush()
    part_b = Department(name="기획", type=DepartmentType.PART, parent=team_b)
    part_a = Department(name="기획", type=DepartmentType.PART, parent=team_a)
    senior = Position(name="상위 직책", level=0)
    leader = Position(name="팀장", level=1)
    member = Position(name="팀원", level=5)
    job = JobFunction(name="개발")
    session.add_all([part_b, part_a, senior, leader, member, job])
    session.flush()

    roles = [
        Role(name="본부 역할", department=headquarters_a),
        Role(name="A팀장", department=team_a, position=leader),
        Role(name="A팀원", department=team_a, position=member, job_function=job, member_status=MemberStatus.REGULAR),
        Role(name="A팀 공통", department=team_a),
        Role(name="A팀 기획파트", department=part_a, position=leader),
        Role(name="B팀장", department=team_b, position=leader, job_function=job),
        Role(name="B팀 기획파트", department=part_b, position=leader),
        Role(name="다음 본부 역할", department=headquarters_b, position=leader, member_status=MemberStatus.REGULAR),
        Role(name="부서 없는 상위 직책", position=senior),
        Role(name="부서 없는 공통 역할", member_status=MemberStatus.REGULAR),
    ]
    system_role = Role(name="시스템 역할", is_system=True)
    session.add_all(list(reversed(roles)) + [system_role])
    session.commit()
    try:
        yield session, roles, headquarters_a, team_a, leader, job, system_role
    finally:
        session.close()
        engine.dispose()


def test_list_roles_orders_by_organization_then_position_with_unassigned_roles_last(role_order_data):
    session, roles, _, _, _, _, system_role = role_order_data
    repository = PostgresRbacRepository(session)

    assert [role.id for role in repository.list_roles()] == [role.id for role in roles]
    assert [role.id for role in repository.list_roles(include_system=True)] == [
        *[role.id for role in roles], system_role.id,
    ]


@pytest.mark.parametrize("filter_name", ["department_id", "job_function_id", "position_id", "member_status"])
def test_list_roles_preserves_organization_order_after_filtering(role_order_data, filter_name):
    session, roles, headquarters, _, leader, job, _ = role_order_data
    values_and_indexes = {
        "department_id": (headquarters.id, range(7)),
        "job_function_id": (job.id, [2, 5]),
        "position_id": (leader.id, [1, 4, 5, 6, 7]),
        "member_status": (MemberStatus.REGULAR, [2, 7, 9]),
    }
    value, indexes = values_and_indexes[filter_name]

    actual = PostgresRbacRepository(session).list_roles(**{filter_name: value})

    assert [role.id for role in actual] == [roles[index].id for index in indexes]


def test_list_roles_uses_department_id_for_equal_order_and_keeps_position_ties_stable():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        first = Department(name="나 팀", type=DepartmentType.TEAM, order_index=0)
        second = Department(name="가 팀", type=DepartmentType.TEAM, order_index=0)
        session.add_all([first, second])
        session.flush()
        # 레거시 NULL 값도 모델 기본값 0과 같은 순서로 취급한다.
        first.order_index = None
        first_position = Position(name="가 직책", level=1)
        second_position = Position(name="나 직책", level=1)
        session.add_all([first_position, second_position])
        session.flush()
        roles = [
            Role(name="나 역할", department=first, position=first_position),
            Role(name="가 역할", department=first, position=second_position),
            Role(name="직책 없는 역할", department=first),
            Role(name="다음 팀 역할", department=second, position=first_position),
        ]
        session.add_all(list(reversed(roles)))
        session.commit()

        assert [role.id for role in PostgresRbacRepository(session).list_roles()] == [role.id for role in roles]
    engine.dispose()


def test_role_name_is_free_form_and_unique():
    """#297: 역할명은 조직 범위에서 파생하지 않고 사용자가 정한다. 중복만 막는다."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    department = Department(name="개발팀", type=DepartmentType.TEAM)
    job_function = JobFunction(name="개발")
    position = Position(name="팀장", level=1)
    permission_set = PermissionSet(
        name="회의 조회",
        description="회의 조회",
        permissions=[Permission(name="meeting:read", area="회의록")],
    )
    other_position = Position(name="파트장", level=2)
    session.add_all([department, job_function, position, other_position, permission_set])
    session.commit()
    service = RbacService(PostgresRbacRepository(session))

    scope = dict(
        department_id=department.id,
        job_function_id=job_function.id,
        permission_set_ids=[permission_set.id],
        meeting_scope="ASSIGNED",
    )
    role = service.create_role(
        name="개발팀 회의 열람자", description="설명", position_id=position.id, **scope
    )
    assert role.name == "개발팀 회의 열람자"

    with pytest.raises(RbacServiceError) as excinfo:
        service.create_role(
            name="개발팀 회의 열람자",
            description="설명",
            position_id=other_position.id,
            **scope,
        )
    assert excinfo.value.status_code == 409

    renamed = service.update_role(
        role.id,
        name="개발팀 회의 관리자",
        department_id=department.id,
        job_function_id=job_function.id,
        position_id=position.id,
        permission_set_ids=[permission_set.id],
    )
    assert renamed.name == "개발팀 회의 관리자"
    session.close()
