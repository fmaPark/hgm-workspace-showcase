import re
from pathlib import Path

from core.permission_registry import (
    DEFAULT_ROLE_PERMISSIONS,
    get_permission_definition,
    permission_names,
    validate_permission_registry,
    PERMISSIONS,
)


def test_permission_registry_is_valid():
    validate_permission_registry()
    assert all(permission.area.strip() for permission in PERMISSIONS)
    assert {"rbac:manage_permission_sets", "rbac:read_history"} <= set(permission_names())


def test_route_required_permissions_are_registered():
    registered = set(permission_names())
    api_root = Path(__file__).resolve().parents[1] / "api"
    patterns = [
        re.compile(r"has_permission\([\"']([^\"']+)[\"']\)"),
        re.compile(r"bearerAuth[\"']?\s*:\s*\[[\"']([^\"']+)[\"']\]"),
    ]

    required = set()
    for path in api_root.rglob("*.py"):
        content = path.read_text(encoding="utf-8")
        for pattern in patterns:
            required.update(pattern.findall(content))

    assert required - registered == set()


def test_unknown_permission_is_not_registry_defined():
    assert get_permission_definition("unknown:permission") is None


def test_user_default_permissions_cover_meeting_workflow():
    user_permissions = set(DEFAULT_ROLE_PERMISSIONS["user"])

    assert {
        "meeting:read",
        "meeting:transcribe",
        "meeting:summarize",
        "meeting:edit_summary",
        "meeting:upload",
        "prompt:read",
        "keyword:read",
        "settings:read_models",
    } <= user_permissions
