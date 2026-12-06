"""조직 배정에 따른 설정 쓰기 권한과 본부 범위를 해석한다."""

from typing import Optional

from fastapi import HTTPException, status

from api import schemas


def assert_scope_payload_valid(is_global: bool, department_id: Optional[int]) -> None:
    """전역이 아닌 프롬프트/키워드는 department_id가 필수다.

    권한 우회(admin)와 데이터 유효성 검사를 분리하기 위해, admin 여부와 무관하게
    모든 쓰기 요청에 적용한다. (admin이라도 비전역 항목에는 department_id 필요)
    """
    if not is_global and department_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="팀 프롬프트/키워드는 department_id가 필요합니다.",
        )


def assert_can_write_scope(
    current_user: schemas.User,
    is_global: bool,
    department_id: Optional[int],
    manage_global_permission: str,
) -> None:
    """프롬프트/키워드의 쓰기(생성·수정·삭제) 권한을 검사한다. (인가 전용)

    - admin: 전체 허용
    - is_global=True(전역 공용): manage_global 권한 보유자만
    - 팀 스코프: 해당 부서의 팀장(매니저 직책)만

    데이터 유효성(비전역이면 department_id 필수)은 assert_scope_payload_valid에서 별도로 검사한다.
    """
    if "admin" in current_user.roles:
        return

    if is_global:
        if manage_global_permission not in current_user.permissions:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"전역 설정 권한('{manage_global_permission}')이 필요합니다.",
            )
        return

    is_manager_of_dept = department_id is not None and any(
        oa.department_id == department_id and oa.is_manager
        for oa in current_user.organization_assignments
    )
    if not is_manager_of_dept:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="해당 팀의 팀장만 프롬프트/키워드를 생성·수정·삭제할 수 있습니다.",
        )


def resolve_headquarters_ids(
    current_user: schemas.User,
    department_repo,
) -> set[int]:
    """사용자의 모든 조직 배정에서 조상 HEADQUARTERS ID를 구한다."""
    headquarters_ids: set[int] = set()
    for assignment in current_user.organization_assignments:
        for department in department_repo.get_full_department_path(assignment.department_id):
            department_type = getattr(department.type, "value", department.type)
            if department_type == "HEADQUARTERS":
                headquarters_ids.add(department.id)
    return headquarters_ids
