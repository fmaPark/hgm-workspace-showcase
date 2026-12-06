"""학습 대상, 작성자 조회 범위와 콘텐츠 편집 권한을 해석한다."""

from typing import Optional

from fastapi import HTTPException, status

from api import schemas
from core.repositories import LearningTarget


def resolve_learning_targets(
    current_user: schemas.User,
    department_repo,
) -> list[LearningTarget]:
    """대상 판정에 쓰는 배정별 (직무, 직급, 소속 경로) 묶음(ADR-025, ADR-029).

    묶음을 유지하는 것이 요점이다. 축별 집합으로 평평하게 만들면 겸임자의 A 배정
    직무와 B 배정 직급·소속이 교차 조합되어, 어느 배정도 만족하지 않는 과정까지
    대상이 된다. 어느 하나의 배정이 조건 전체를 만족해야 한다.

    소속은 배정 소속과 그 조상 소속 id를 함께 넘긴다. 상위 소속에 편성한 과정이
    하위 소속 구성원에게도 열려야 하기 때문이다.
    """
    targets = set()
    for assignment in current_user.organization_assignments:
        department_id = getattr(assignment, "department_id", None)
        department_scope = (
            tuple(
                sorted(
                    department.id
                    for department in department_repo.get_full_department_path(department_id)
                )
            )
            if department_id is not None
            else ()
        )
        targets.add(
            (
                getattr(assignment, "job_function_id", None),
                getattr(assignment, "position_id", None),
                department_scope,
            )
        )
    return sorted(
        targets,
        key=lambda target: (target[0] or 0, target[1] or 0, target[2]),
    )


def resolve_visible_author_ids(
    current_user: schemas.User,
    department_repo,
    user_repo,
) -> Optional[set[int]]:
    """조회 계층 범위. None이면 전체 허용(플랫폼 관리자)이다(ADR-024)."""
    if "admin" in current_user.roles:
        return None

    visible = {current_user.id}
    managed_departments = [
        assignment.department_id
        for assignment in current_user.organization_assignments
        if assignment.is_manager
    ]
    for department_id in managed_departments:
        for descendant_id in department_repo.list_descendant_department_ids(department_id):
            for member in user_repo.list_department_members(descendant_id):
                visible.add(member.user_id)
    return visible


def assert_can_edit_learning_object(
    current_user: schemas.User,
    created_by_id: Optional[int],
) -> None:
    """수정·삭제·검토 요청은 작성자 본인과 플랫폼 관리자만 가능하다(ADR-024)."""
    if "admin" in current_user.roles:
        return
    if created_by_id is not None and created_by_id == current_user.id:
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="본인이 만든 학습 콘텐츠만 수정할 수 있습니다.",
    )
