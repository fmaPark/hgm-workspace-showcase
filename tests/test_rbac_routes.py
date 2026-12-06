from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api import auth
from api.main import app
from core.persistence.database import get_db
from core.persistence.models import (
    Base,
    MemberStatus,
    Permission,
    PermissionChangeHistory,
    PermissionSet,
    Role,
    User,
    user_roles,
)
from core.persistence.rbac_repo import PostgresRbacRepository
from core.services import rbac_triggers


@pytest.fixture
def rbac_http():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    actor = User(username="rbac actor", is_active=True)
    member = User(
        username="rbac member", is_active=True, member_status=MemberStatus.REGULAR
    )
    read = Permission(name="meeting:read", area="회의록")
    edit = Permission(name="meeting:edit_summary", area="회의록")
    permission_set = PermissionSet(
        name="existing permissions", description="existing permissions", permissions=[read]
    )
    role = Role(
        name="existing role", description="existing role", permission_sets=[permission_set]
    )
    session.add_all([actor, member, role, edit])
    session.commit()
    current_user = SimpleNamespace(
        id=actor.id,
        roles=[],
        permissions=[
            "rbac:read",
            "rbac:assign",
            "rbac:manage_roles",
            "rbac:manage_permission_sets",
        ],
    )
    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[auth.get_current_active_user] = lambda: current_user
    client = TestClient(app, raise_server_exceptions=False)
    try:
        yield SimpleNamespace(
            client=client,
            session=session,
            current_user=current_user,
            member=member,
            read=read,
            edit=edit,
            permission_set=permission_set,
            role=role,
        )
    finally:
        client.close()
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
        session.close()
        engine.dispose()


def test_role_list_route_includes_system_roles(rbac_http):
    ctx = rbac_http
    ctx.session.add(Role(name="user", description="user", is_system=True))
    ctx.session.commit()

    response = ctx.client.get("/rbac/roles")

    assert response.status_code == 200
    listed = {item["name"]: item["is_system"] for item in response.json()["items"]}
    assert listed == {"existing role": False, "user": True}


def test_rbac_mutation_http_success_contract(rbac_http):
    ctx = rbac_http
    created_set = ctx.client.post(
        "/rbac/permission-sets",
        json={
            "name": "new permissions",
            "description": "new permissions",
            "permission_ids": [ctx.read.id],
        },
    )
    assert created_set.status_code == 201
    permission_set_id = created_set.json()["id"]
    assert created_set.json()["permission_ids"] == [ctx.read.id]
    assert created_set.json()["created_by_id"] == ctx.current_user.id

    created_role = ctx.client.post(
        "/rbac/roles",
        json={
            "name": "new role",
            "description": "new role",
            "permission_set_ids": [permission_set_id],
        },
    )
    assert created_role.status_code == 201
    role_id = created_role.json()["id"]
    assert created_role.json()["permission_set_ids"] == [permission_set_id]
    assert created_role.json()["member_count"] == 0

    updated_role = ctx.client.patch(
        f"/rbac/roles/{role_id}",
        json={
            "name": "renamed role",
            "department_id": None,
            "job_function_id": None,
            "position_id": None,
            "permission_set_ids": [permission_set_id],
        },
    )
    assert updated_role.status_code == 200
    assert updated_role.json()["name"] == "renamed role"
    updated_set = ctx.client.patch(
        f"/rbac/permission-sets/{permission_set_id}",
        json={"name": "renamed permissions", "permission_ids": [ctx.edit.id]},
    )
    assert updated_set.status_code == 200
    assert updated_set.json()["name"] == "renamed permissions"
    assert updated_set.json()["permission_ids"] == [ctx.edit.id]

    granted = ctx.client.post(
        f"/rbac/roles/{role_id}/members", json={"user_ids": [ctx.member.id]}
    )
    assert granted.status_code == 200
    assert granted.json() == {"items": [{"user_id": ctx.member.id, "outcome": "GRANTED"}]}
    revoked = ctx.client.delete(f"/rbac/roles/{role_id}/members/{ctx.member.id}")
    assert revoked.status_code == 204
    assert revoked.content == b""

    for path in (f"/rbac/roles/{role_id}", f"/rbac/permission-sets/{permission_set_id}"):
        deleted = ctx.client.delete(path)
        assert deleted.status_code == 204
        assert deleted.content == b""
    ctx.session.expire_all()
    assert ctx.session.get(Role, role_id) is None
    assert ctx.session.get(PermissionSet, permission_set_id) is None
    assert ctx.session.query(PermissionChangeHistory).count() == 8


@pytest.mark.parametrize("kind", ["role", "permission_set"])
def test_rbac_delete_conflict_preserves_flat_response_and_history(rbac_http, kind):
    ctx = rbac_http
    if kind == "role":
        ctx.member.roles.append(ctx.role)
        ctx.session.commit()
        path = f"/rbac/roles/{ctx.role.id}"
        expected = {"detail": "역할을 보유한 회원이 있어 삭제할 수 없습니다.", "member_count": 1}
    else:
        path = f"/rbac/permission-sets/{ctx.permission_set.id}"
        expected = {"detail": "역할에서 사용 중인 권한 세트는 삭제할 수 없습니다.", "role_count": 1}

    response = ctx.client.delete(path)

    assert response.status_code == 409
    assert response.json() == expected
    ctx.session.flush()
    ctx.session.expire_all()
    assert ctx.session.get(Role, ctx.role.id) is not None
    assert ctx.session.get(PermissionSet, ctx.permission_set.id) is not None
    assert ctx.session.query(PermissionChangeHistory).count() == 0


@pytest.mark.parametrize(
    ("method", "path", "payload", "detail"),
    [
        ("PATCH", "/rbac/roles/999999", {"name": "missing"}, "역할을 찾을 수 없습니다."),
        ("DELETE", "/rbac/roles/999999", None, "역할을 찾을 수 없습니다."),
        ("POST", "/rbac/roles/999999/members", {"user_ids": [1]}, "역할을 찾을 수 없습니다."),
        ("POST", "/rbac/roles/999999/members/revoke", {"user_ids": [1]}, "역할을 찾을 수 없습니다."),
        ("DELETE", "/rbac/roles/999999/members/1", None, "역할을 찾을 수 없습니다."),
        ("PATCH", "/rbac/permission-sets/999999", {"name": "missing"}, "권한 세트를 찾을 수 없습니다."),
        ("DELETE", "/rbac/permission-sets/999999", None, "권한 세트를 찾을 수 없습니다."),
    ],
)
def test_rbac_missing_mutation_target_returns_404(rbac_http, method, path, payload, detail):
    response = rbac_http.client.request(method, path, json=payload)

    assert response.status_code == 404
    assert response.json() == {"detail": detail}
    assert rbac_http.session.query(PermissionChangeHistory).count() == 0


@pytest.mark.parametrize("operation", ["role", "permission_set", "membership"])
def test_rbac_mutation_requires_its_permission(rbac_http, operation):
    ctx = rbac_http
    ctx.current_user.permissions = ["rbac:read"]
    if operation == "role":
        path = "/rbac/roles"
        payload = {
            "name": "forbidden role",
            "description": "forbidden role",
            "permission_set_ids": [ctx.permission_set.id],
        }
    elif operation == "permission_set":
        path = "/rbac/permission-sets"
        payload = {"name": "forbidden permissions", "description": "forbidden permissions"}
    else:
        path = f"/rbac/roles/{ctx.role.id}/members"
        payload = {"user_ids": [ctx.member.id]}

    response = ctx.client.post(path, json=payload)

    assert response.status_code == 403
    assert isinstance(response.json()["detail"], str)
    assert ctx.session.query(Role).count() == 1
    assert ctx.session.query(PermissionSet).count() == 1
    assert ctx.session.execute(select(user_roles)).all() == []
    assert ctx.session.query(PermissionChangeHistory).count() == 0


def test_rbac_history_failure_rolls_back_membership_and_history(rbac_http, monkeypatch):
    ctx = rbac_http
    original_record = rbac_triggers.record_permission_change

    def fail_after_history_write(db, **values):
        original_record(db, **values)
        db.flush()
        raise RuntimeError("injected permission history failure")

    monkeypatch.setattr(rbac_triggers, "record_permission_change", fail_after_history_write)
    response = ctx.client.post(
        f"/rbac/roles/{ctx.role.id}/members", json={"user_ids": [ctx.member.id]}
    )

    assert response.status_code == 500
    ctx.session.flush()
    ctx.session.expire_all()
    assert ctx.session.execute(select(user_roles)).all() == []
    assert ctx.session.query(PermissionChangeHistory).count() == 0


@pytest.mark.parametrize("kind", ["role", "permission_set"])
@pytest.mark.parametrize("method", ["POST", "PATCH"])
def test_rbac_database_name_conflict_returns_409_and_preserves_state(
    rbac_http, monkeypatch, kind, method
):
    ctx = rbac_http
    if kind == "role":
        model = Role
        existing = ctx.role
        path = "/rbac/roles"
        payload = {
            "name": existing.name,
            "description": "attempted change",
            "department_id": None,
            "job_function_id": None,
            "position_id": None,
            "permission_set_ids": [ctx.permission_set.id],
        }
        target_values = {"permission_sets": [ctx.permission_set]}
        expected_detail = "역할명 또는 조직 범위가 이미 사용 중입니다."
        # 중복 사전 조회 이후 다른 요청이 같은 이름을 선점한 상황을 재현한다.
        # 실제 INSERT/UPDATE와 SQLite unique 제약은 그대로 실행한다.
        monkeypatch.setattr(PostgresRbacRepository, "find_role_by_name", lambda self, name: None)
    else:
        model = PermissionSet
        existing = ctx.permission_set
        path = "/rbac/permission-sets"
        payload = {
            "name": existing.name,
            "description": "attempted change",
            "permission_ids": [ctx.edit.id],
        }
        target_values = {"permissions": [ctx.read]}
        expected_detail = "같은 이름의 권한 세트가 이미 있습니다."
    if method == "PATCH":
        target = model(name="update target", description="original description", **target_values)
        ctx.session.add(target)
        ctx.session.commit()
        path = f"{path}/{target.id}"
    before = ctx.session.execute(
        select(model.id, model.name, model.description).order_by(model.id)
    ).all()

    response = ctx.client.request(method, path, json=payload)

    assert response.status_code == 409
    assert response.json() == {"detail": expected_detail}
    ctx.session.flush()
    ctx.session.expire_all()
    assert ctx.session.execute(
        select(model.id, model.name, model.description).order_by(model.id)
    ).all() == before
    assert [item.id for item in ctx.role.permission_sets] == [ctx.permission_set.id]
    assert [item.id for item in ctx.permission_set.permissions] == [ctx.read.id]
    if method == "PATCH":
        if kind == "role":
            assert [item.id for item in target.permission_sets] == [ctx.permission_set.id]
        else:
            assert [item.id for item in target.permissions] == [ctx.read.id]
    assert ctx.session.query(PermissionChangeHistory).count() == 0
