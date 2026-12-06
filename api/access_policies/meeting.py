"""회의 존재 여부와 조직 접근 범위를 검사한다."""

from typing import Optional, Sequence
import uuid

from fastapi import Depends, HTTPException, status

from api import schemas
from api.authentication import get_current_active_user
from core import config, get_meeting_repo, get_department_repo, get_user_repo
from core.services.executive_meeting import can_access_executive_meetings
from core.services.meeting_scope import is_meeting_department_authorized, is_meeting_department_readable


def _has_meeting_department_access(
    meeting_department_id: Optional[int],
    authorized_department_ids: Sequence[int],
    department_repo,
) -> bool:
    if meeting_department_id is None:
        return False

    authorized_department_id_set = set(authorized_department_ids)
    if meeting_department_id in authorized_department_id_set:
        return True

    meeting_department_path = department_repo.get_full_department_path(meeting_department_id)
    meeting_department_path_ids = {department.id for department in meeting_department_path}
    return bool(authorized_department_id_set & meeting_department_path_ids)


async def get_meeting_access(
    meeting_id: uuid.UUID,
    current_user: schemas.User = Depends(get_current_active_user),
    meeting_repo=Depends(get_meeting_repo),
    department_repo=Depends(get_department_repo),
    user_repo=Depends(get_user_repo),
) -> schemas.Meeting:
    """회의 존재 여부와 조직 접근 범위만 검사한다.

    작업 권한은 각 route의 has_permission(...)이 담당한다. 여기서 meeting:read까지
    요구하면 meeting:delete/transcribe 같은 전용 권한만 가진 역할이 자기 작업을
    수행하지 못한다.
    """
    meeting = meeting_repo.get(meeting_id)
    if meeting is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meeting not found")

    if getattr(meeting, "is_executive", False):
        if not can_access_executive_meetings(current_user, user_repo):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this meeting")
        return meeting

    # 사용자가 미팅에 접근할 수 있는지 확인
    if "admin" not in current_user.roles:
        if not is_meeting_department_authorized(meeting.department_id, current_user, department_repo):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this meeting")

    return meeting


async def get_meeting_read_access(
    meeting_id: uuid.UUID,
    current_user: schemas.User = Depends(get_current_active_user),
    meeting_repo=Depends(get_meeting_repo),
    department_repo=Depends(get_department_repo),
    user_repo=Depends(get_user_repo),
) -> schemas.Meeting:
    """읽기 라우트 전용 조직 범위. 작업 권한은 라우트의 meeting:read로 검사한다."""
    meeting = meeting_repo.get(meeting_id)
    if meeting is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meeting not found")
    if getattr(meeting, "is_executive", False):
        if not can_access_executive_meetings(current_user, user_repo):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this meeting")
        return meeting
    if "admin" not in current_user.roles and not is_meeting_department_readable(
        meeting.department_id, current_user, department_repo,
        business_headquarters_id=config.BUSINESS_HEADQUARTERS_DEPARTMENT_ID,
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have access to this meeting")
    return meeting
