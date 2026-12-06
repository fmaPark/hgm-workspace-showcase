"""인증 facade와 분리된 접근 정책의 HTTP·저장소 연결 계약."""

from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from api import auth, schemas
from api.routes.meetings import router as meetings_router
from core import get_department_repo, get_meeting_repo, get_user_repo
from core.persistence.department_repo import PostgresDepartmentRepository
from core.persistence.learning_repo import PostgresLearningRepository
from core.persistence.models import (
    Base,
    Department as DbDepartment,
    DepartmentType as DbDepartmentType,
    JobFunction,
    LearningCourse,
    LearningCourseDepartment,
    LearningCourseJobFunction,
    LearningCoursePosition,
    Position,
)
from core.schemas import Department, DepartmentType, User, UserOrganizationAssignment


def _user(**overrides):
    values = {"id": 7, "username": "member", "is_active": True, "is_verified": True}
    values.update(overrides)
    return schemas.User.model_validate(User(**values))


def _assignment(department_id=12, job_function_id=1, position_id=10, is_manager=False, id=1):
    return UserOrganizationAssignment(
        id=id, user_id=7, department_id=department_id,
        job_function_id=job_function_id, position_id=position_id,
        is_manager=is_manager,
    )


DEPARTMENTS = {
    1: Department(id=1, name="회사", type=DepartmentType.COMPANY),
    10: Department(id=10, name="개발본부", type=DepartmentType.HEADQUARTERS, parent_id=1),
    11: Department(id=11, name="개발팀", type=DepartmentType.TEAM, parent_id=10),
    12: Department(id=12, name="개발파트", type=DepartmentType.PART, parent_id=11),
    13: Department(id=13, name="운영팀", type=DepartmentType.TEAM, parent_id=10),
    20: Department(id=20, name="사업본부", type=DepartmentType.HEADQUARTERS, parent_id=1),
    21: Department(id=21, name="사업팀", type=DepartmentType.TEAM, parent_id=20),
}


class DepartmentRepo:
    def __init__(self):
        self.path_requests = []
        self.descendant_requests = []

    def get_full_department_path(self, department_id):
        self.path_requests.append(department_id)
        path = []
        while department_id is not None:
            department = DEPARTMENTS[department_id]
            path.insert(0, department)
            department_id = department.parent_id
        return path

    def list_descendant_department_ids(self, department_id):
        self.descendant_requests.append(department_id)
        return {11: [11, 12], 20: [20, 21], 21: [21]}[department_id]


class UserRepo:
    def __init__(self, user):
        self.user = user
        self.lookups = []
        self.member_requests = []

    def get_user_by_id(self, user_id):
        self.lookups.append(user_id)
        return self.user if self.user is not None and self.user.id == user_id else None

    def list_department_members(self, department_id):
        self.member_requests.append(department_id)
        return [SimpleNamespace(user_id=user_id) for user_id in {
            11: [7, 8], 12: [8, 9], 20: [20], 21: [21],
        }[department_id]]


class MeetingRepo:
    def __init__(self, meeting_id, department_id=12, missing=False):
        self.meeting = None if missing else SimpleNamespace(id=meeting_id, department_id=department_id)
        self.deleted_ids = []

    def get(self, meeting_id):
        return self.meeting if self.meeting is not None and self.meeting.id == meeting_id else None

    def soft_delete(self, meeting_id):
        self.deleted_ids.append(meeting_id)
        return True


@pytest.fixture()
def auth_http():
    user_repo = UserRepo(_user())
    app = FastAPI()
    app.dependency_overrides[get_user_repo] = lambda: user_repo

    @app.get("/access")
    def access(user=Depends(auth.get_current_user)):
        return {"id": user.id}

    @app.get("/refresh")
    def refresh(user=Depends(auth.get_current_user_from_refresh_token)):
        return {"id": user.id}

    @app.get("/registration")
    def registration(ticket=Depends(auth.require_registration_ticket)):
        return ticket._asdict()

    @app.get("/permission")
    def permission(user=Depends(auth.has_permission("meeting:delete"))):
        return {"id": user.id}

    with TestClient(app) as client:
        yield SimpleNamespace(app=app, client=client, user_repo=user_repo)


def _token(kind):
    if kind == "registration":
        return auth.create_registration_ticket("7", "discord@gmail.com")
    return getattr(auth, f"create_{kind}_token")({"sub": "7"})


@pytest.mark.parametrize("endpoint", ["access", "refresh", "registration"])
@pytest.mark.parametrize("token_kind", ["access", "refresh", "registration"])
def test_token_types_are_isolated_through_http_dependencies(auth_http, endpoint, token_kind):
    response = auth_http.client.get(f"/{endpoint}", headers={"Authorization": f"Bearer {_token(token_kind)}"})

    if endpoint == token_kind:
        assert response.status_code == 200
        assert response.json() == (
            {"discord_id": "7", "discord_email": "discord@gmail.com"}
            if endpoint == "registration" else {"id": 7}
        )
        assert auth_http.user_repo.lookups == ([] if endpoint == "registration" else [7])
    else:
        assert response.status_code == 401
        assert response.json() == {"detail": "Could not validate credentials"}
        assert response.headers["www-authenticate"] == "Bearer"
        assert auth_http.user_repo.lookups == []


@pytest.mark.parametrize("case", ["malformed", "expired", "no-subject", "legacy-subject", "deleted-user"])
def test_invalid_access_credentials_preserve_http_error_and_bearer_challenge(auth_http, case):
    if case == "malformed":
        token = "not-a-signed-jwt"
    elif case == "expired":
        token = auth.create_access_token({"sub": "7"}, timedelta(minutes=-1))
    elif case == "no-subject":
        token = auth.create_access_token({})
    elif case == "legacy-subject":
        token = auth.create_access_token({"sub": "legacy-username"})
    else:
        token = auth.create_access_token({"sub": "999"})

    response = auth_http.client.get("/access", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    assert response.json() == {"detail": "Could not validate credentials"}
    assert response.headers["www-authenticate"] == "Bearer"
    assert auth_http.user_repo.lookups == ([999] if case == "deleted-user" else [])


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Basic abc"}])
def test_bearer_transport_rejection_is_distinct_from_invalid_token(auth_http, headers):
    response = auth_http.client.get("/access", headers=headers)

    assert response.status_code == 403
    assert "www-authenticate" not in response.headers
    assert auth_http.user_repo.lookups == []


def test_inactive_admin_cannot_bypass_active_user_dependency(auth_http):
    auth_http.user_repo.user = _user(roles=["admin"], is_active=False)

    response = auth_http.client.get("/permission", headers={"Authorization": f"Bearer {_token('access')}"})

    assert response.status_code == 400
    assert response.json() == {"detail": "Inactive user"}
    assert "www-authenticate" not in response.headers


@pytest.mark.parametrize("override_name", ["get_current_user", "get_current_active_user", "get_meeting_access"])
def test_public_facade_dependency_overrides_reach_pre_registered_meeting_routes(override_name):
    app = FastAPI()
    app.include_router(meetings_router, prefix="/meetings")
    meeting_id = uuid4()
    repo = MeetingRepo(meeting_id)
    app.dependency_overrides[get_meeting_repo] = lambda: repo
    app.dependency_overrides[get_department_repo] = DepartmentRepo
    user = _user(permissions=["meeting:delete"], organization_assignments=[_assignment()])
    if override_name == "get_meeting_access":
        # 범위 의존성을 override해야만 미배정 사용자에게 이 회의가 열린다.
        user.organization_assignments = []
        app.dependency_overrides[auth.get_current_user] = lambda: user
        app.dependency_overrides[auth.get_meeting_access] = lambda: repo.meeting
    else:
        app.dependency_overrides[getattr(auth, override_name)] = lambda: user

    with TestClient(app) as client:
        response = client.delete(f"/meetings/{meeting_id}")

    assert response.status_code == 204
    assert repo.deleted_ids == [meeting_id]


@pytest.mark.parametrize(
    ("roles", "permissions", "scopes", "department_id", "missing", "expected", "detail"),
    [
        ([], ["meeting:delete"], ["ASSIGNED"], 12, False, 204, None),
        ([], ["meeting:read"], ["ASSIGNED"], 12, False, 403, "Required permission 'meeting:delete' not found."),
        ([], ["meeting:delete"], ["ASSIGNED"], 11, False, 403, "You do not have access to this meeting"),
        ([], ["meeting:delete"], ["TEAM"], 11, False, 204, None),
        ([], ["meeting:delete"], ["TEAM"], 13, False, 403, "You do not have access to this meeting"),
        ([], ["meeting:delete"], ["ALL"], None, False, 403, "You do not have access to this meeting"),
        (["admin"], [], ["NONE"], None, False, 204, None),
        (["admin"], [], ["ALL"], 12, True, 404, "Meeting not found"),
    ],
    ids=["operation-only", "read-is-not-delete", "parent-not-assigned", "team-parent", "team-sibling", "all-null-department", "admin-null-department", "admin-missing"],
)
def test_meeting_action_permission_and_department_scope_remain_independent(
    roles, permissions, scopes, department_id, missing, expected, detail,
):
    app = FastAPI()
    app.include_router(meetings_router, prefix="/meetings")
    meeting_id = uuid4()
    repo = MeetingRepo(meeting_id, department_id, missing)
    user = _user(
        roles=roles, permissions=permissions, meeting_scopes=scopes,
        organization_assignments=[_assignment()],
    )
    user_repo = UserRepo(user)
    app.dependency_overrides[get_user_repo] = lambda: user_repo
    app.dependency_overrides[get_meeting_repo] = lambda: repo
    app.dependency_overrides[get_department_repo] = DepartmentRepo

    with TestClient(app) as client:
        response = client.delete(
            f"/meetings/{meeting_id}", headers={"Authorization": f"Bearer {_token('access')}"},
        )

    assert response.status_code == expected
    assert repo.deleted_ids == ([meeting_id] if expected == 204 else [])
    if detail:
        assert response.json() == {"detail": detail}
    # 여러 권한 의존성이 연결되어도 같은 인증 의존성은 한 요청에 한 번 평가한다.
    assert user_repo.lookups == [7]


@pytest.mark.parametrize(
    ("roles", "permissions", "assignments", "is_global", "department_id", "allowed"),
    [
        (["admin"], [], [], True, None, True),
        ([], ["prompt:manage_global"], [], True, None, True),
        ([], ["keyword:manage_global"], [], True, None, False),
        ([], [], [_assignment(is_manager=True)], True, None, False),
        ([], [], [_assignment(is_manager=True)], False, 12, True),
        ([], ["prompt:manage_global"], [_assignment()], False, 12, False),
        ([], [], [_assignment(department_id=11, is_manager=True)], False, 12, False),
        ([], [], [_assignment(is_manager=True)], False, None, False),
    ],
    ids=["admin", "global-permission", "different-global-permission", "manager-not-global", "same-team-manager", "global-not-team-manager", "parent-manager-not-own-team", "missing-team"],
)
def test_scope_write_policy_does_not_mix_global_permissions_and_team_manager_grants(
    roles, permissions, assignments, is_global, department_id, allowed,
):
    user = _user(roles=roles, permissions=permissions, organization_assignments=assignments)
    if allowed:
        assert auth.assert_can_write_scope(user, is_global, department_id, "prompt:manage_global") is None
    else:
        with pytest.raises(HTTPException) as error:
            auth.assert_can_write_scope(user, is_global, department_id, "prompt:manage_global")
        assert error.value.status_code == 403
        assert error.value.detail == (
            "전역 설정 권한('prompt:manage_global')이 필요합니다."
            if is_global else "해당 팀의 팀장만 프롬프트/키워드를 생성·수정·삭제할 수 있습니다."
        )


def test_admin_scope_permission_does_not_replace_non_global_payload_validation():
    assert auth.assert_can_write_scope(_user(roles=["admin"]), False, None, "prompt:manage_global") is None
    with pytest.raises(HTTPException) as error:
        auth.assert_scope_payload_valid(False, None)
    assert error.value.status_code == 400
    assert error.value.detail == "팀 프롬프트/키워드는 department_id가 필요합니다."
    assert auth.assert_scope_payload_valid(True, None) is None


def test_visible_authors_include_only_self_and_managed_subtrees_across_assignments():
    user = _user(organization_assignments=[
        _assignment(department_id=11, is_manager=True),
        _assignment(department_id=20, is_manager=False, id=2),
        _assignment(department_id=21, is_manager=True, id=3),
    ])
    departments, users = DepartmentRepo(), UserRepo(user)

    visible = auth.resolve_visible_author_ids(user, departments, users)

    assert visible == {7, 8, 9, 21}
    assert departments.descendant_requests == [11, 21]
    assert users.member_requests == [11, 12, 21]


def test_visible_authors_admin_sentinel_skips_repository_lookups():
    user = _user(roles=["admin"], organization_assignments=[_assignment(is_manager=True)])
    departments, users = DepartmentRepo(), UserRepo(user)

    assert auth.resolve_visible_author_ids(user, departments, users) is None
    assert departments.descendant_requests == []
    assert users.member_requests == []


def test_headquarters_resolution_deduplicates_ancestors_and_accepts_enum_or_string_types():
    paths = {
        12: [SimpleNamespace(id=1, type="COMPANY"), SimpleNamespace(id=10, type=DepartmentType.HEADQUARTERS)],
        13: [SimpleNamespace(id=10, type="HEADQUARTERS")],
        21: [SimpleNamespace(id=20, type="HEADQUARTERS"), SimpleNamespace(id=21, type="TEAM")],
    }
    repo = SimpleNamespace(get_full_department_path=lambda department_id: paths[department_id])
    user = _user(organization_assignments=[
        _assignment(department_id=12), _assignment(department_id=13, id=2), _assignment(department_id=21, id=3),
    ])

    assert auth.resolve_headquarters_ids(user, repo) == {10, 20}


@pytest.mark.parametrize(
    ("roles", "created_by_id", "allowed"),
    [([], 7, True), ([], 8, False), ([], None, False), (["admin"], 8, True), (["admin"], None, True)],
)
def test_learning_edit_policy_requires_authorship_even_for_team_managers(roles, created_by_id, allowed):
    user = _user(roles=roles, organization_assignments=[_assignment(is_manager=True)])
    if allowed:
        assert auth.assert_can_edit_learning_object(user, created_by_id) is None
    else:
        with pytest.raises(HTTPException) as error:
            auth.assert_can_edit_learning_object(user, created_by_id)
        assert error.value.status_code == 403
        assert error.value.detail == "본인이 만든 학습 콘텐츠만 수정할 수 있습니다."


@pytest.fixture()
def learning_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        for department in DEPARTMENTS.values():
            session.add(DbDepartment(
                id=department.id, name=department.name,
                type=DbDepartmentType(department.type.value), parent_id=department.parent_id,
            ))
        session.add_all([
            JobFunction(id=1, name="개발"), JobFunction(id=2, name="기획"),
            Position(id=10, name="팀원", level=10), Position(id=20, name="팀장", level=20),
        ])
        session.commit()
        yield session
    engine.dispose()


def _course(session, code, job=None, position=None, department=None):
    course = LearningCourse(code=code, title=code, status="PUBLISHED")
    session.add(course)
    session.flush()
    for model, field, value in [
        (LearningCourseJobFunction, "job_function_id", job),
        (LearningCoursePosition, "position_id", position),
        (LearningCourseDepartment, "department_id", department),
    ]:
        if value is not None:
            session.add(model(course_id=course.id, **{field: value}))
    session.commit()


def test_learning_resolver_to_repository_does_not_cross_combine_assignment_axes(learning_db):
    for code, job, position, department in [
        ("dev-staff-in-hq", 1, 10, 10),
        ("business-lead", 2, 20, 20),
        ("cross-job-position", 1, 20, None),
        ("cross-job-department", 1, None, 20),
        ("cross-position-department", None, 20, 10),
        ("outside-sibling-team", 1, 10, 13),
        ("open-to-all", None, None, None),
    ]:
        _course(learning_db, code, job, position, department)
    user = _user(organization_assignments=[
        _assignment(department_id=12, job_function_id=1, position_id=10),
        _assignment(department_id=21, job_function_id=2, position_id=20, id=2),
    ])
    departments = PostgresDepartmentRepository(learning_db)
    targets = auth.resolve_learning_targets(user, departments)

    available = PostgresLearningRepository(learning_db).list_available_courses(targets)

    assert {course.code for course in available} == {"dev-staff-in-hq", "business-lead", "open-to-all"}


def test_learning_resolver_without_assignments_only_exposes_unrestricted_courses(learning_db):
    _course(learning_db, "restricted", department=10)
    _course(learning_db, "open")
    targets = auth.resolve_learning_targets(_user(), PostgresDepartmentRepository(learning_db))

    assert targets == []
    assert [course.code for course in PostgresLearningRepository(learning_db).list_available_courses(targets)] == ["open"]


def test_learning_target_normalization_keeps_missing_axes_and_deduplicates_complete_assignments():
    # 경계 데이터에 빠진 축이 있어도 다른 배정의 값으로 보충하지 않는다.
    assignments = [
        SimpleNamespace(department_id=12, job_function_id=1, position_id=10),
        SimpleNamespace(department_id=12, job_function_id=1, position_id=10),
        SimpleNamespace(department_id=None, job_function_id=None, position_id=20),
    ]
    user = SimpleNamespace(organization_assignments=assignments)
    departments = DepartmentRepo()

    assert auth.resolve_learning_targets(user, departments) == [(None, 20, ()), (1, 10, (1, 10, 11, 12))]
    assert None not in departments.path_requests
