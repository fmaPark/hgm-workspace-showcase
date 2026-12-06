from datetime import datetime, timedelta
import inspect
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from api import auth, schemas
from core.schemas import UserOrganizationAssignment


def make_user(**overrides):
    data = {
        "id": 1,
        "username": "testuser",
        "email": "test@test.com",
        "is_active": True,
        "is_verified": True,
        "roles": [],
        "permissions": [],
        "organization_assignments": [],
        "created_at": datetime.now(),
        "updated_at": datetime.now(),
        "last_login_at": None,
    }
    data.update(overrides)
    return schemas.User(**data)


def test_decode_token_rejects_token_with_wrong_type():
    token = auth.create_access_token({"sub": "testuser"}, expires_delta=timedelta(minutes=1))

    with pytest.raises(HTTPException) as exc_info:
        auth.decode_token(token, auth.REFRESH_TOKEN_TYPE)

    assert exc_info.value.status_code == 401


def test_decode_token_rejects_token_without_subject():
    token = auth.create_token({}, auth.ACCESS_TOKEN_TYPE, timedelta(minutes=1))

    with pytest.raises(HTTPException) as exc_info:
        auth.decode_token(token, auth.ACCESS_TOKEN_TYPE)

    assert exc_info.value.status_code == 401


def test_get_user_from_token_returns_schema_user():
    token = auth.create_access_token({"sub": "7"}, expires_delta=timedelta(minutes=1))
    user_repo = MagicMock()
    user_repo.get_user_by_id.return_value = make_user(id=7, username="testuser")

    current_user = auth._get_user_from_token(token, auth.ACCESS_TOKEN_TYPE, user_repo)

    assert current_user.username == "testuser"
    # sub는 동명이인이 있을 수 있는 username이 아니라 고유 user id로 조회한다
    user_repo.get_user_by_id.assert_called_once_with(7)


def test_get_user_from_token_rejects_legacy_username_subject():
    """sub가 username이던 구버전 토큰은 500이 아니라 401로 거절되어야 한다(재로그인 유도)."""
    token = auth.create_access_token({"sub": "testuser"}, expires_delta=timedelta(minutes=1))
    user_repo = MagicMock()

    with pytest.raises(HTTPException) as exc_info:
        auth._get_user_from_token(token, auth.ACCESS_TOKEN_TYPE, user_repo)

    assert exc_info.value.status_code == 401
    user_repo.get_user_by_id.assert_not_called()


def test_get_current_active_user_rejects_inactive_user():
    inactive_user = make_user(is_active=False)

    with pytest.raises(HTTPException) as exc_info:
        import anyio

        anyio.run(auth.get_current_active_user, inactive_user)

    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_has_permission_allows_admin_without_explicit_permission():
    checker = auth.has_permission("rbac:assign")
    admin = make_user(roles=["admin"], permissions=[])

    assert await checker(admin) == admin


@pytest.mark.asyncio
async def test_has_permission_rejects_missing_permission():
    checker = auth.has_permission("rbac:assign")
    user = make_user(roles=[], permissions=[])

    with pytest.raises(HTTPException) as exc_info:
        await checker(user)

    assert exc_info.value.status_code == 403


def test_resolve_learning_targets_keeps_department_path_per_assignment():
    """겸임 배정마다 소속과 조상 소속 id를 따로 묶는다(ADR-029)."""
    current_user = make_user(
        organization_assignments=[
            UserOrganizationAssignment(id=1, user_id=1, department_id=12, job_function_id=1, position_id=10),
            UserOrganizationAssignment(id=2, user_id=1, department_id=20, job_function_id=2, position_id=20),
        ],
    )
    paths = {12: [1, 10, 11, 12], 20: [1, 20]}
    department_repo = MagicMock()
    department_repo.get_full_department_path.side_effect = lambda department_id: [
        SimpleNamespace(id=value) for value in paths[department_id]
    ]

    assert auth.resolve_learning_targets(current_user, department_repo) == [
        (1, 10, (1, 10, 11, 12)),
        (2, 20, (1, 20)),
    ]


@pytest.mark.asyncio
async def test_get_meeting_access_rejects_unassigned_department():
    meeting_id = uuid4()
    current_user = make_user(
        roles=[],
        organization_assignments=[
            UserOrganizationAssignment(id=1, user_id=1, department_id=1, job_function_id=1, position_id=1)
        ],
    )
    meeting = SimpleNamespace(department_id=2)
    meeting_repo = MagicMock()
    meeting_repo.get.return_value = meeting
    department_repo = MagicMock()
    department_repo.get_full_department_path.return_value = []

    with pytest.raises(HTTPException) as exc_info:
        kwargs = {
            "current_user": current_user,
            "meeting_repo": meeting_repo,
        }
        if "department_repo" in inspect.signature(auth.get_meeting_access).parameters:
            kwargs["department_repo"] = department_repo
        await auth.get_meeting_access(meeting_id, **kwargs)

    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
async def test_get_meeting_access_allows_admin_for_any_department():
    meeting_id = uuid4()
    admin = make_user(roles=["admin"])
    meeting = SimpleNamespace(department_id=2)
    meeting_repo = MagicMock()
    meeting_repo.get.return_value = meeting

    assert await auth.get_meeting_access(meeting_id, current_user=admin, meeting_repo=meeting_repo) == meeting
