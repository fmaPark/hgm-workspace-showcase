import pytest

from core.schemas import Department, DepartmentType, User, UserOrganizationAssignment
from core.services.meeting_scope import (
    is_meeting_department_authorized,
    is_meeting_department_readable,
    resolve_authorized_department_ids,
    resolve_meeting_department_scope,
    resolve_meeting_read_scope,
)


COMPANY = Department(id=1, name="회사", type=DepartmentType.COMPANY)
HEADQUARTERS = Department(id=2, name="본부", type=DepartmentType.HEADQUARTERS, parent_id=1)
TEAM = Department(id=3, name="팀", type=DepartmentType.TEAM, parent_id=2)
PART = Department(id=4, name="파트", type=DepartmentType.PART, parent_id=3)

# 부서 id -> 루트부터 자신까지의 조직 경로
PATHS = {
    1: [COMPANY],
    2: [COMPANY, HEADQUARTERS],
    3: [COMPANY, HEADQUARTERS, TEAM],
    4: [COMPANY, HEADQUARTERS, TEAM, PART],
}


class DepartmentRepo:
    def __init__(self, paths=None):
        self.paths = paths or PATHS

    def get_full_department_path(self, department_id):
        return self.paths[department_id]


def make_user(department_id, scopes):
    assignment = UserOrganizationAssignment(
        id=1, user_id=1, department_id=department_id, job_function_id=1, position_id=1
    )
    return User(id=1, username="member", organization_assignments=[assignment], meeting_scopes=scopes)


def test_meeting_scope_resolves_assigned_team_headquarters_none_and_all():
    repo = DepartmentRepo()
    user = make_user(4, ["ASSIGNED"])
    assert resolve_authorized_department_ids(user, repo) == [4]
    user.meeting_scopes = ["TEAM", "HEADQUARTERS"]
    assert resolve_authorized_department_ids(user, repo) == [2, 3]
    user.meeting_scopes = ["NONE"]
    assert resolve_authorized_department_ids(user, repo) == []
    user.meeting_scopes = ["ALL"]
    assert resolve_authorized_department_ids(user, repo) is None


def test_team_scope_on_company_assignment_grants_nothing():
    """COMPANY 직접 배정 + TEAM scope는 경로에 TEAM이 없으므로 아무 부서도 얻지 못한다.

    배정 부서로 대체하면 COMPANY가 subtree root가 되어 전사 회의록이 열린다.
    """
    repo = DepartmentRepo()
    user = make_user(1, ["TEAM"])
    assert resolve_authorized_department_ids(user, repo) == []
    assert is_meeting_department_authorized(3, user, repo) is False
    assert is_meeting_department_authorized(1, user, repo) is False


def test_team_scope_on_headquarters_assignment_grants_nothing():
    repo = DepartmentRepo()
    user = make_user(2, ["TEAM"])
    assert resolve_authorized_department_ids(user, repo) == []
    assert is_meeting_department_authorized(3, user, repo) is False


def test_headquarters_scope_on_company_assignment_grants_nothing():
    repo = DepartmentRepo()
    user = make_user(1, ["HEADQUARTERS"])
    assert resolve_authorized_department_ids(user, repo) == []
    assert is_meeting_department_authorized(2, user, repo) is False


def test_missing_scope_type_does_not_widen_other_scopes():
    """TEAM이 없는 배정이라도 함께 가진 HEADQUARTERS/ASSIGNED는 그대로 동작한다."""
    repo = DepartmentRepo()
    user = make_user(2, ["ASSIGNED", "TEAM", "HEADQUARTERS"])
    assert resolve_authorized_department_ids(user, repo) == [2]
    assert is_meeting_department_authorized(3, user, repo) is True
    assert is_meeting_department_authorized(1, user, repo) is False


@pytest.fixture
def business_department_repo():
    development = Department(id=10, name="개발 본부", type=DepartmentType.HEADQUARTERS, parent_id=1)
    development_team = Department(id=11, name="개발 팀", type=DepartmentType.TEAM, parent_id=10)
    development_part = Department(id=12, name="개발 파트", type=DepartmentType.PART, parent_id=11)
    development_sibling = Department(id=13, name="다른 개발 팀", type=DepartmentType.TEAM, parent_id=10)
    business = Department(id=20, name="사업 본부", type=DepartmentType.HEADQUARTERS, parent_id=1)
    business_team = Department(id=21, name="사업기획", type=DepartmentType.TEAM, parent_id=20)
    business_part = Department(id=22, name="사업기획 파트", type=DepartmentType.PART, parent_id=21)
    business_sibling = Department(id=23, name="대외협력", type=DepartmentType.TEAM, parent_id=20)
    business_sibling_part = Department(id=24, name="대외협력 파트", type=DepartmentType.PART, parent_id=23)
    # 이름이 같아도 다른 본부·팀을 사업본부로 취급해서는 안 된다.
    other = Department(id=30, name="사업 본부", type=DepartmentType.HEADQUARTERS, parent_id=1)
    same_name_team = Department(id=31, name="사업 본부", type=DepartmentType.TEAM, parent_id=30)
    return DepartmentRepo({
        1: [COMPANY],
        10: [COMPANY, development],
        11: [COMPANY, development, development_team],
        12: [COMPANY, development, development_team, development_part],
        13: [COMPANY, development, development_sibling],
        20: [COMPANY, business],
        21: [COMPANY, business, business_team],
        22: [COMPANY, business, business_team, business_part],
        23: [COMPANY, business, business_sibling],
        24: [COMPANY, business, business_sibling, business_sibling_part],
        30: [COMPANY, other],
        31: [COMPANY, other, same_name_team],
    })


@pytest.mark.parametrize("department_id", [20, 21, 22])
def test_business_members_can_read_only_headquarters_even_with_none_scope(business_department_repo, department_id):
    repo = business_department_repo
    user = make_user(department_id, ["NONE"])

    assert resolve_meeting_read_scope(user, repo, business_headquarters_id=20) == {
        "exact": {20}, "subtree": set(),
    }
    assert is_meeting_department_readable(20, user, repo, business_headquarters_id=20) is True
    for meeting_department_id in (1, 10, 11, 12, 13, 21, 22, 23, 24, 30, 31, None):
        assert is_meeting_department_readable(
            meeting_department_id, user, repo, business_headquarters_id=20,
        ) is False
    assert is_meeting_department_authorized(20, user, repo) is False


def test_business_read_exception_keeps_assigned_scope_exact(business_department_repo):
    repo = business_department_repo
    user = make_user(22, ["ASSIGNED"])

    assert resolve_meeting_read_scope(user, repo, business_headquarters_id=20) == {
        "exact": {20, 22}, "subtree": set(),
    }
    assert is_meeting_department_readable(22, user, repo, business_headquarters_id=20) is True
    assert is_meeting_department_readable(21, user, repo, business_headquarters_id=20) is False
    assert is_meeting_department_readable(23, user, repo, business_headquarters_id=20) is False
    assert resolve_meeting_department_scope(user, repo) == {"exact": {22}, "subtree": set()}
    assert is_meeting_department_authorized(20, user, repo) is False


def test_business_read_exception_preserves_team_scope_without_opening_sibling_teams(business_department_repo):
    repo = business_department_repo
    user = make_user(22, ["TEAM"])

    assert resolve_meeting_read_scope(user, repo, business_headquarters_id=20) == {
        "exact": {20}, "subtree": {21},
    }
    for department_id in (20, 21, 22):
        assert is_meeting_department_readable(department_id, user, repo, business_headquarters_id=20) is True
    for department_id in (23, 24):
        assert is_meeting_department_readable(department_id, user, repo, business_headquarters_id=20) is False
    assert is_meeting_department_authorized(20, user, repo) is False
    assert is_meeting_department_authorized(21, user, repo) is True


@pytest.mark.parametrize("scopes", [["ASSIGNED"], ["TEAM"], ["HEADQUARTERS"], ["NONE"]])
def test_business_read_exception_does_not_widen_development_for_dual_assignment(business_department_repo, scopes):
    repo = business_department_repo
    user = make_user(22, scopes)
    user.organization_assignments.append(UserOrganizationAssignment(
        id=2, user_id=1, department_id=12, job_function_id=1, position_id=1,
    ))
    existing_scope = resolve_meeting_department_scope(user, repo)

    assert resolve_meeting_read_scope(user, repo, business_headquarters_id=20) == {
        "exact": existing_scope["exact"] | {20}, "subtree": existing_scope["subtree"],
    }
    for department_id in (1, 10, 11, 12, 13, 21, 22, 23, 24, 30, 31):
        assert is_meeting_department_readable(
            department_id, user, repo, business_headquarters_id=20,
        ) == is_meeting_department_authorized(department_id, user, repo)
    assert resolve_meeting_department_scope(user, repo) == existing_scope


@pytest.mark.parametrize("department_id", [1, 10, 11, 12, 30, 31])
def test_non_business_members_do_not_gain_business_headquarters_access(business_department_repo, department_id):
    repo = business_department_repo
    user = make_user(department_id, ["ASSIGNED"])

    assert resolve_meeting_read_scope(user, repo, business_headquarters_id=20) == resolve_meeting_department_scope(user, repo)
    assert is_meeting_department_readable(20, user, repo, business_headquarters_id=20) is False


def test_business_read_exception_uses_id_after_department_rename(business_department_repo):
    repo = business_department_repo
    repo.paths[20][-1].name = "대외사업 본부"
    user = make_user(22, ["NONE"])

    assert is_meeting_department_readable(20, user, repo, business_headquarters_id=20) is True
    assert is_meeting_department_readable(30, user, repo, business_headquarters_id=20) is False


@pytest.mark.parametrize("configured_id", [1, 10, 21, 22, 30, 31, 999])
def test_business_read_exception_requires_configured_headquarters_in_assignment_path(business_department_repo, configured_id):
    repo = business_department_repo
    user = make_user(22, ["NONE"])

    assert resolve_meeting_read_scope(user, repo, business_headquarters_id=configured_id) == {
        "exact": set(), "subtree": set(),
    }
    for department_id in (1, 10, 20, 21, 22, 30, 31):
        assert is_meeting_department_readable(
            department_id, user, repo, business_headquarters_id=configured_id,
        ) is False


def test_business_read_exception_requires_an_organization_assignment(business_department_repo):
    user = User(id=1, username="unassigned", meeting_scopes=["NONE"])

    assert resolve_meeting_read_scope(user, business_department_repo, business_headquarters_id=20) == {
        "exact": set(), "subtree": set(),
    }
    assert is_meeting_department_readable(20, user, business_department_repo, business_headquarters_id=20) is False


@pytest.mark.parametrize("scopes", [[], ["ASSIGNED"], ["TEAM"], ["HEADQUARTERS"], ["NONE"], ["ALL"]])
def test_read_scope_without_config_preserves_existing_policy(business_department_repo, scopes):
    repo = business_department_repo
    user = make_user(22, scopes)

    assert resolve_meeting_read_scope(user, repo) == resolve_meeting_department_scope(user, repo)
    for department_id in (1, 10, 11, 12, 13, 20, 21, 22, 23, 24, 30, 31, None):
        assert is_meeting_department_readable(department_id, user, repo) == is_meeting_department_authorized(department_id, user, repo)


@pytest.mark.parametrize("roles,scopes", [(["admin"], ["NONE"]), ([], ["ALL"])])
@pytest.mark.parametrize("configured_id", [None, 20])
def test_read_scope_preserves_unrestricted_roles_and_rejects_unassigned_meeting(business_department_repo, roles, scopes, configured_id):
    repo = business_department_repo
    user = make_user(22, scopes)
    user.roles = roles

    assert resolve_meeting_read_scope(user, repo, business_headquarters_id=configured_id) is None
    for department_id in (1, 10, 11, 20, 21, 30, 31):
        assert is_meeting_department_readable(department_id, user, repo, business_headquarters_id=configured_id) is True
    assert is_meeting_department_readable(None, user, repo, business_headquarters_id=configured_id) is False
