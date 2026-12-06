"""공통 작업 권한을 검사하는 FastAPI 의존성."""

from fastapi import Depends, HTTPException, status

from api import schemas
from api.authentication import get_current_active_user


def has_permission(required_permission: str):
    """
    권한을 확인하는 의존성을 생성하는 팩토리 함수입니다.

    :param required_permission: 필요한 권한의 이름 (예: "department:create")
    """

    async def _check_permission(current_user: schemas.User = Depends(get_current_active_user)):
        # 'admin' 역할은 모든 권한을 가집니다.
        if "admin" in current_user.roles:
            return current_user

        # 사용자에게 필요한 권한이 있는지 확인합니다.
        if required_permission not in current_user.permissions:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Required permission '{required_permission}' not found.")

        return current_user

    return _check_permission
