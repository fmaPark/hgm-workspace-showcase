from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import BackgroundTasks
from fastapi.testclient import TestClient
from pydantic import ValidationError

from api import auth, schemas
from api.main import app
from api.routes import rbac as rbac_routes
from api.schemas.rbac import RoleCreateRequest, RoleUpdateRequest
from core.persistence.models import MemberStatus
from core.services import rbac_mutation_service
from core.services.role_auto_matching import RoleSyncResult


def test_role_create_accepts_empty_organization_scope():
    """비운 항목은 "전체"라는 유효한 값이다."""
    request = RoleCreateRequest(
        name="전자결재 관리자",
        description="조직도와 무관한 수동 부여 전용 역할",
        department_id=None,
        job_function_id=None,
        position_id=None,
        permission_set_ids=[1],
    )

    assert (request.department_id, request.job_function_id, request.position_id) == (None, None, None)


def test_role_create_requires_permission_set():
    with pytest.raises(ValidationError):
        RoleCreateRequest(
            name="개발팀-개발-팀원",
            description="개발팀 팀원 역할",
            department_id=1,
            job_function_id=2,
            position_id=3,
            permission_set_ids=[],
        )


def test_role_create_accepts_eligible_member_status_scope():
    request = RoleCreateRequest(
        name="수습회원",
        description="수습회원 자동 역할",
        member_status="PROBATIONARY",
        permission_set_ids=[1],
    )

    assert request.member_status == MemberStatus.PROBATIONARY


def test_role_create_rejects_withdrawn_member_status_scope():
    with pytest.raises(ValidationError):
        RoleCreateRequest(
            name="탈퇴 역할",
            description="자동 부여될 수 없는 역할",
            member_status="WITHDRAWN",
            permission_set_ids=[1],
        )


def test_status_only_role_creation_defers_initial_holder_backfill(monkeypatch):
    request = RoleCreateRequest(
        name="정회원",
        description="정회원 자동 역할",
        member_status="REGULAR",
        permission_set_ids=[1],
    )
    background_tasks = BackgroundTasks()
    db = MagicMock()
    created_role = SimpleNamespace(id=31)
    create_with_effects = MagicMock(return_value=created_role)
    monkeypatch.setattr(rbac_routes, "get_rbac_repo", MagicMock())
    monkeypatch.setattr(rbac_mutation_service, "create_role_with_effects", create_with_effects)

    result = rbac_routes.create_role(
        request,
        background_tasks,
        db=db,
        current_user=SimpleNamespace(id=7),
    )

    assert result is created_role
    assert create_with_effects.call_args.kwargs["sync_holders"] is False
    assert db.commit.call_count == 1
    assert len(background_tasks.tasks) == 1
    task = background_tasks.tasks[0]
    assert task.func is rbac_routes.sync_role_holders_in_batches
    assert task.kwargs == {"role_id": 31, "changed_by_id": 7}


def test_organization_scoped_role_creation_keeps_immediate_sync(monkeypatch):
    request = RoleCreateRequest(
        name="개발본부 정회원",
        description="개발본부 정회원 자동 역할",
        department_id=11,
        member_status="REGULAR",
        permission_set_ids=[1],
    )
    background_tasks = BackgroundTasks()
    db = MagicMock()
    created_role = SimpleNamespace(id=32)
    create_with_effects = MagicMock(return_value=created_role)
    monkeypatch.setattr(rbac_routes, "get_rbac_repo", MagicMock())
    monkeypatch.setattr(rbac_mutation_service, "create_role_with_effects", create_with_effects)

    rbac_routes.create_role(
        request,
        background_tasks,
        db=db,
        current_user=SimpleNamespace(id=7),
    )

    assert create_with_effects.call_args.kwargs["sync_holders"] is True
    assert background_tasks.tasks == []


def test_role_update_to_status_only_defers_holder_backfill(monkeypatch):
    request = RoleUpdateRequest(
        department_id=None,
        job_function_id=None,
        position_id=None,
        member_status="REGULAR",
        permission_set_ids=[1],
    )
    background_tasks = BackgroundTasks()
    db = MagicMock()
    current_role = SimpleNamespace(
        id=33,
        department_id=11,
        job_function_id=None,
        position_id=None,
        member_status=None,
    )
    updated_role = SimpleNamespace(id=33)
    repo = MagicMock()
    repo.get_role_detail.return_value = current_role
    update_with_effects = MagicMock(return_value=updated_role)
    monkeypatch.setattr(rbac_routes, "get_rbac_repo", MagicMock(return_value=repo))
    monkeypatch.setattr(rbac_mutation_service, "update_role_with_effects", update_with_effects)

    result = rbac_routes.update_role(
        33,
        request,
        background_tasks,
        db=db,
        current_user=SimpleNamespace(id=7),
    )

    assert result is updated_role
    assert update_with_effects.call_args.kwargs["sync_holders"] is False
    assert db.commit.call_count == 1
    assert len(background_tasks.tasks) == 1
    task = background_tasks.tasks[0]
    assert task.func is rbac_routes.sync_role_holders_in_batches
    assert task.kwargs == {
        "role_id": 33,
        "changed_by_id": 7,
        "reason": "역할 수정 회원 상태 역할 백필",
    }


def test_role_update_from_status_only_defers_existing_holder_cleanup(monkeypatch):
    request = RoleUpdateRequest(
        department_id=11,
        job_function_id=None,
        position_id=None,
        member_status="REGULAR",
        permission_set_ids=[1],
    )
    background_tasks = BackgroundTasks()
    db = MagicMock()
    repo = MagicMock()
    repo.get_role_detail.return_value = SimpleNamespace(
        id=34,
        department_id=None,
        job_function_id=None,
        position_id=None,
        member_status="REGULAR",
    )
    update_with_effects = MagicMock(return_value=SimpleNamespace(id=34))
    monkeypatch.setattr(rbac_routes, "get_rbac_repo", MagicMock(return_value=repo))
    monkeypatch.setattr(rbac_mutation_service, "update_role_with_effects", update_with_effects)

    rbac_routes.update_role(
        34,
        request,
        background_tasks,
        db=db,
        current_user=SimpleNamespace(id=7),
    )

    assert update_with_effects.call_args.kwargs["sync_holders"] is False
    assert len(background_tasks.tasks) == 1


def test_organization_scoped_role_update_keeps_immediate_sync(monkeypatch):
    request = RoleUpdateRequest(
        department_id=12,
        job_function_id=None,
        position_id=None,
        member_status="REGULAR",
        permission_set_ids=[1],
    )
    background_tasks = BackgroundTasks()
    db = MagicMock()
    repo = MagicMock()
    repo.get_role_detail.return_value = SimpleNamespace(
        id=35,
        department_id=11,
        job_function_id=None,
        position_id=None,
        member_status="REGULAR",
    )
    update_with_effects = MagicMock(return_value=SimpleNamespace(id=35))
    monkeypatch.setattr(rbac_routes, "get_rbac_repo", MagicMock(return_value=repo))
    monkeypatch.setattr(rbac_mutation_service, "update_role_with_effects", update_with_effects)

    rbac_routes.update_role(
        35,
        request,
        background_tasks,
        db=db,
        current_user=SimpleNamespace(id=7),
    )

    assert update_with_effects.call_args.kwargs["sync_holders"] is True
    assert background_tasks.tasks == []


def test_manual_role_holder_sync_is_retryable_and_reports_changes(monkeypatch):
    db = MagicMock()
    repo = MagicMock()
    repo.get_role_detail.return_value = SimpleNamespace(id=36, is_system=False)
    sync_in_batches = MagicMock(
        return_value=[
            RoleSyncResult(user_id=1, granted_role_ids=[36], revoked_role_ids=[]),
            RoleSyncResult(user_id=2, granted_role_ids=[], revoked_role_ids=[36]),
            RoleSyncResult(user_id=3, granted_role_ids=[], revoked_role_ids=[]),
        ]
    )
    monkeypatch.setattr(rbac_routes, "get_rbac_repo", MagicMock(return_value=repo))
    monkeypatch.setattr(rbac_mutation_service, "sync_role_holders_in_batches", sync_in_batches)

    result = rbac_routes.sync_role_holders(
        36,
        db=db,
        current_user=SimpleNamespace(id=7),
    )

    assert result == schemas.RoleHolderSyncResponse(
        role_id=36,
        processed_count=3,
        granted_count=1,
        revoked_count=1,
    )
    sync_in_batches.assert_called_once_with(
        rbac_routes.SessionLocal,
        role_id=36,
        changed_by_id=7,
        reason="관리자 역할 보유자 수동 재동기화",
    )


def test_manual_role_holder_sync_rejects_system_role(monkeypatch):
    repo = MagicMock()
    repo.get_role_detail.return_value = SimpleNamespace(id=1, is_system=True)
    sync_in_batches = MagicMock()
    monkeypatch.setattr(rbac_routes, "get_rbac_repo", MagicMock(return_value=repo))
    monkeypatch.setattr(rbac_mutation_service, "sync_role_holders_in_batches", sync_in_batches)

    with pytest.raises(rbac_routes.HTTPException) as error:
        rbac_routes.sync_role_holders(
            1,
            db=MagicMock(),
            current_user=SimpleNamespace(id=7),
        )

    assert error.value.status_code == 400
    sync_in_batches.assert_not_called()


def test_role_update_keeps_omitted_fields_out_of_the_payload():
    """생략은 그대로 허용해야 부분 수정이 동작한다."""
    assert RoleUpdateRequest(name="개발팀-개발-팀장").model_dump(exclude_unset=True) == {
        "name": "개발팀-개발-팀장"
    }


@pytest.fixture
def client():
    admin = schemas.User(
        id=1,
        username="admin",
        email="admin@test.com",
        is_active=True,
        is_verified=True,
        roles=["admin"],
        permissions=[],
        created_at=datetime.now(),
        updated_at=datetime.now(),
        last_login_at=None,
    )
    app.dependency_overrides[auth.get_current_active_user] = lambda: admin
    yield TestClient(app)
    app.dependency_overrides = {}


@pytest.mark.parametrize(
    "field",
    [
        "name",
        "description",
        "permission_set_ids",
        "meeting_scope",
    ],
)
def test_role_patch_rejects_explicit_null(client, field):
    """명시적 null은 서비스·저장소까지 흘러가 500이 되므로 스키마에서 422로 막는다."""
    response = client.patch("/rbac/roles/1", json={field: None})

    assert response.status_code == 422
    assert [error["loc"] for error in response.json()["detail"]] == [["body", field]]


@pytest.mark.parametrize("field", ["department_id", "job_function_id", "position_id", "member_status"])
def test_role_patch_accepts_explicit_null_scope(field):
    """조직 범위의 null은 "전체로 비움"이라는 요청이라 생략과 구분해서 받아야 한다."""
    assert RoleUpdateRequest(**{field: None}).model_dump(exclude_unset=True) == {field: None}


@pytest.mark.parametrize("field", ["name", "description", "permission_ids"])
def test_permission_set_patch_rejects_explicit_null(client, field):
    response = client.patch("/rbac/permission-sets/1", json={field: None})

    assert response.status_code == 422
    assert [error["loc"] for error in response.json()["detail"]] == [["body", field]]
