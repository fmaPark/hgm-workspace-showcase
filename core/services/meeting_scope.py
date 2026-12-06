from typing import Dict, List, Optional, Set

from core.schemas import DepartmentType, MeetingScope


def _nearest_scope_department(department_id: int, target_type: DepartmentType, department_repo) -> Optional[int]:
    """배정 부서의 조직 경로에서 target_type에 해당하는 가장 가까운 상위 부서.

    대상 타입이 경로에 없으면 None을 돌려준다. 배정 부서로 대체하면 COMPANY에 직접
    배정된 사용자의 TEAM scope가 COMPANY 전체를 subtree root로 잡아 권한이 확대된다.
    """
    path = department_repo.get_full_department_path(department_id)
    target = next((department for department in reversed(path) if department.type == target_type), None)
    return target.id if target else None


def resolve_authorized_department_ids(user, department_repo) -> Optional[List[int]]:
    scope = resolve_meeting_department_scope(user, department_repo)
    if scope is None:
        return None
    return sorted(scope["exact"] | scope["subtree"])


def resolve_meeting_department_scope(user, department_repo) -> Optional[Dict[str, Set[int]]]:
    """Return exact and hierarchical department grants for list/detail resolvers."""
    if "admin" in user.roles:
        return None
    scopes = set(user.meeting_scopes or [MeetingScope.ASSIGNED.value])
    if MeetingScope.ALL.value in scopes:
        return None
    exact: Set[int] = set()
    subtree: Set[int] = set()
    for assignment in user.organization_assignments:
        if MeetingScope.ASSIGNED.value in scopes:
            exact.add(assignment.department_id)
        for scope_value, target_type in (
            (MeetingScope.TEAM.value, DepartmentType.TEAM),
            (MeetingScope.HEADQUARTERS.value, DepartmentType.HEADQUARTERS),
        ):
            if scope_value not in scopes:
                continue
            target_id = _nearest_scope_department(assignment.department_id, target_type, department_repo)
            if target_id is not None:
                subtree.add(target_id)
    return {"exact": exact, "subtree": subtree}


def resolve_meeting_read_scope(
    user, department_repo, business_headquarters_id: Optional[int] = None,
) -> Optional[Dict[str, Set[int]]]:
    """기존 범위에 사업본부 구성원의 본부 회의 열람만 정확 일치로 추가한다.

    역할의 scope나 subtree는 넓히지 않는다. 겸직자의 다른 본부 및 사업본부
    하위 팀 회의에는 기존 정책을 그대로 적용하며 쓰기 작업에서는 사용하지 않는다.
    """
    scope = resolve_meeting_department_scope(user, department_repo)
    if scope is None or business_headquarters_id is None:
        return scope
    for assignment in user.organization_assignments:
        path = department_repo.get_full_department_path(assignment.department_id)
        if any(
            department.id == business_headquarters_id and department.type == DepartmentType.HEADQUARTERS
            for department in path
        ):
            scope["exact"].add(business_headquarters_id)
            break
    return scope


def _is_department_in_scope(meeting_department_id, scope, department_repo) -> bool:
    if meeting_department_id is None:
        return False
    if scope is None:
        return True
    if meeting_department_id in scope["exact"]:
        return True
    if not scope["subtree"]:
        return False
    path_ids = {department.id for department in department_repo.get_full_department_path(meeting_department_id)}
    return bool(path_ids & scope["subtree"])


def is_meeting_department_authorized(meeting_department_id: Optional[int], user, department_repo) -> bool:
    if meeting_department_id is None:
        return False
    scope = resolve_meeting_department_scope(user, department_repo)
    return _is_department_in_scope(meeting_department_id, scope, department_repo)


def is_meeting_department_readable(
    meeting_department_id: Optional[int], user, department_repo,
    business_headquarters_id: Optional[int] = None,
) -> bool:
    if meeting_department_id is None:
        return False
    scope = resolve_meeting_read_scope(user, department_repo, business_headquarters_id)
    return _is_department_in_scope(meeting_department_id, scope, department_repo)
