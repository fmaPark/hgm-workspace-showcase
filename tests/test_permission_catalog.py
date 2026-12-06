from types import SimpleNamespace

from core.services.permission_catalog import build_permission_catalog


def test_catalog_groups_permissions_and_prioritizes_exact_matches():
    permissions = [
        SimpleNamespace(id=1, name="rbac:read", description="조회", area="권한"),
        SimpleNamespace(id=2, name="rbac:read_history", description="이력 조회", area="권한"),
        SimpleNamespace(id=3, name="meeting:read", description="회의 조회", area="회의록"),
    ]
    groups = build_permission_catalog(
        permissions,
        {"rbac:read": ["GET /rbac/roles"]},
        q="rbac:read",
    )

    assert [group["area"] for group in groups] == ["권한"]
    assert [item.name for item in groups[0]["items"]] == [
        "rbac:read",
        "rbac:read_history",
    ]
    assert groups[0]["items"][0].endpoints == ["GET /rbac/roles"]
