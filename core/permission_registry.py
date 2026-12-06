from dataclasses import dataclass
import logging
from typing import Dict, Iterable, List

from sqlalchemy.orm import Session

from core.persistence.models import Permission, Role


@dataclass(frozen=True)
class PermissionDefinition:
    name: str
    description: str
    area: str


logger = logging.getLogger(__name__)


PERMISSIONS: List[PermissionDefinition] = [
    PermissionDefinition("meeting:read", "회의 목록과 상세 정보를 조회합니다.", "회의록"),
    PermissionDefinition("meeting:transcribe", "회의 녹음 파일의 STT 변환을 요청합니다.", "회의록"),
    PermissionDefinition("meeting:summarize", "회의록 요약 생성을 요청합니다.", "회의록"),
    PermissionDefinition("meeting:edit_summary", "생성된 회의록 요약 내용을 수정합니다.", "회의록"),
    PermissionDefinition("meeting:upload", "회의 요약 결과를 외부 서비스에 업로드합니다.", "회의록"),
    PermissionDefinition("meeting:delete", "회의를 휴지통으로 이동합니다.", "회의록"),
    PermissionDefinition("meeting:restore", "삭제된 회의를 복원합니다.", "회의록"),
    PermissionDefinition("meeting:read_deleted", "삭제된 회의 목록을 조회합니다.", "회의록"),
    PermissionDefinition("meeting:purge", "삭제된 회의를 영구 삭제합니다.", "회의록"),
    PermissionDefinition("department:read", "조직/부서 정보를 조회합니다.", "조직"),
    PermissionDefinition("department:create", "조직/부서를 생성합니다.", "조직"),
    PermissionDefinition("department:update", "조직/부서 정보를 수정합니다.", "조직"),
    PermissionDefinition("department:delete", "조직/부서를 삭제합니다.", "조직"),
    PermissionDefinition("prompt:read", "프롬프트 설정을 조회합니다.", "프롬프트"),
    PermissionDefinition("prompt:create", "프롬프트 설정을 생성합니다.", "프롬프트"),
    PermissionDefinition("prompt:update", "프롬프트 설정을 수정합니다.", "프롬프트"),
    PermissionDefinition("prompt:delete", "프롬프트 설정을 삭제합니다.", "프롬프트"),
    PermissionDefinition("prompt:manage_global", "프롬프트를 전역(전체 공용)으로 설정/해제합니다.", "프롬프트"),
    PermissionDefinition("keyword:read", "키워드 설정을 조회합니다.", "키워드"),
    PermissionDefinition("keyword:create", "키워드 설정을 생성합니다.", "키워드"),
    PermissionDefinition("keyword:update", "키워드 설정을 수정합니다.", "키워드"),
    PermissionDefinition("keyword:delete", "키워드 설정을 삭제합니다.", "키워드"),
    PermissionDefinition("keyword:manage_global", "키워드를 전역(전체 공용)으로 설정/해제합니다.", "키워드"),
    PermissionDefinition("user:read", "사용자 목록과 상세 정보를 조회합니다.", "사용자"),
    PermissionDefinition("user:update", "사용자 기본 정보를 수정합니다.", "사용자"),
    PermissionDefinition("user:delete", "사용자를 삭제하거나 비활성화합니다.", "사용자"),
    PermissionDefinition("user:manage_approval", "가입 대기 사용자의 승인/반려를 처리합니다.", "사용자"),
    PermissionDefinition("rbac:read", "역할과 권한 설정을 조회합니다.", "권한"),
    PermissionDefinition("rbac:manage_roles", "역할을 생성하고 관리합니다.", "권한"),
    PermissionDefinition("rbac:manage_permissions", "권한을 생성하고 관리합니다.", "권한"),
    PermissionDefinition("rbac:manage_permission_sets", "권한 세트를 생성하고 수정·삭제합니다.", "권한"),
    PermissionDefinition("rbac:assign", "사용자/역할에 역할과 권한을 할당합니다.", "권한"),
    PermissionDefinition("rbac:read_history", "권한 변경 이력을 조회합니다.", "권한"),
    PermissionDefinition("settings:read_llm", "LLM 설정을 조회합니다.", "시스템 설정"),
    PermissionDefinition("settings:manage_llm", "LLM 설정을 수정합니다.", "시스템 설정"),
    PermissionDefinition("settings:read_models", "사용 가능한 모델 목록을 조회합니다.", "시스템 설정"),
    PermissionDefinition("asana:read", "Asana 연동 설정을 조회합니다.", "외부 연동"),
    PermissionDefinition("asana:manage", "Asana 연동 설정을 수정합니다.", "외부 연동"),
    PermissionDefinition("plane:read", "Plane 연동 설정을 조회합니다.", "외부 연동"),
    PermissionDefinition("plane:manage", "Plane 연동 설정을 수정합니다.", "외부 연동"),
    PermissionDefinition("permission_sync:manage", "외부 서비스 권한 동기화 실패를 조회하고 재처리합니다.", "외부 연동"),
    PermissionDefinition("inquiry:read", "문의 매핑과 미연동 GitHub 이슈를 조회합니다.", "문의"),
    PermissionDefinition("inquiry:manage", "GitHub 이슈를 Plane에 링크하거나 재동기화/링크해제합니다.", "문의"),
    PermissionDefinition("discord:read_channel", "Discord 카테고리/채널 관리 목록을 조회합니다.", "Discord"),
    PermissionDefinition("discord:read_rooms", "Discord 방제 채널방 목록과 참여자를 조회합니다.", "Discord"),
    PermissionDefinition("discord:manage_rooms", "Discord 방제 채널방을 생성하고 참여자를 관리합니다.", "Discord"),
    PermissionDefinition("discord:manage_organization_sync", "조직 정보를 Discord 서버에 동기화합니다.", "Discord"),
    PermissionDefinition("discord:manage_permission_policy", "Discord 채널/카테고리 권한 정책을 조회하고 수정합니다.", "Discord"),
    PermissionDefinition("discord:manage_sync_settings", "Discord 조직 동기화 설정을 조회하고 수정합니다.", "Discord"),
    PermissionDefinition("discord:read_meeting_rooms", "Discord 회의실 예약 목록과 상세 정보를 조회합니다.", "Discord"),
    PermissionDefinition("discord:manage_meeting_rooms", "Discord 회의실 예약을 생성하고 참석자와 상태를 관리합니다.", "Discord"),
    PermissionDefinition("approval:read", "전자결재 양식과 결재 요청 정보를 조회합니다.", "전자결재"),
    PermissionDefinition("approval:create", "전자결재 기안을 작성하고 상신합니다.", "전자결재"),
    PermissionDefinition("approval:approve", "배정된 전자결재 요청을 승인하거나 반려합니다.", "전자결재"),
    PermissionDefinition("approval:admin", "전자결재 요청과 설정을 관리자 권한으로 조회합니다.", "전자결재"),
    PermissionDefinition("learning:read", "학습 과정과 지식 콘텐츠를 조회합니다.", "학습"),
    PermissionDefinition("learning:progress", "본인의 학습 진도와 확인 문제 결과를 기록합니다.", "학습"),
    PermissionDefinition("learning:author", "본인이 만든 학습 콘텐츠와 과정을 작성하고 수정합니다.", "학습"),
    PermissionDefinition("learning:publish", "학습 콘텐츠의 검토 요청을 승인하거나 반려하고 게시합니다.", "학습"),
    PermissionDefinition("learning:grant_badge", "구성원에게 학습 배지를 수동으로 지급하거나 회수합니다.", "학습"),
    PermissionDefinition("learning:admin", "학습 운영 담당자(HR)가 구성원 진도·수료와 배지를 관리합니다.", "학습"),
    PermissionDefinition("org:read_members", "구성원 목록을 조회합니다.", "조직"),
    PermissionDefinition("org:manage_positions", "직책 및 직무 위계를 관리합니다.", "조직"),
    PermissionDefinition("history:read", "조직 및 회원 이력을 조회합니다.", "조직"),
    PermissionDefinition("backup:read", "DB 백업 목록과 상태를 조회합니다.", "데이터베이스 백업"),
    PermissionDefinition("backup:create", "DB 백업을 생성하고 Google Drive에 업로드합니다.", "데이터베이스 백업"),
]

DEFAULT_ROLE_PERMISSIONS: Dict[str, List[str] | str] = {
    "admin": "*",
    "user": [
        "meeting:read",
        "meeting:transcribe",
        "meeting:summarize",
        "meeting:edit_summary",
        "meeting:upload",
        "department:read",
        "prompt:read",
        "prompt:create",
        "prompt:update",
        "prompt:delete",
        "keyword:read",
        "keyword:create",
        "keyword:update",
        "keyword:delete",
        "settings:read_models",
        "approval:read",
        "approval:create",
        "approval:approve",
        "learning:read",
        "learning:progress",
        "org:read_members"
    ],
}


def permission_names() -> List[str]:
    return [permission.name for permission in PERMISSIONS]


def get_permission_definition(name: str) -> PermissionDefinition | None:
    return next((permission for permission in PERMISSIONS if permission.name == name), None)


def validate_permission_registry() -> None:
    names = permission_names()
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise ValueError(f"Duplicate permission definitions: {', '.join(duplicates)}")
    empty_areas = sorted(permission.name for permission in PERMISSIONS if not permission.area.strip())
    if empty_areas:
        raise ValueError(f"Permission areas must not be empty: {', '.join(empty_areas)}")

    known_names = set(names)
    missing_defaults = sorted(
        permission
        for configured in DEFAULT_ROLE_PERMISSIONS.values()
        if configured != "*"
        for permission in configured
        if permission not in known_names
    )
    if missing_defaults:
        raise ValueError(f"Default role permissions are not defined: {', '.join(missing_defaults)}")


def sync_permissions_with_db(db: Session, prune_stale: bool = True) -> Dict[str, int]:
    validate_permission_registry()

    created = 0
    updated = 0
    deleted = 0
    assigned = 0

    definitions = {definition.name: definition for definition in PERMISSIONS}
    existing_permissions = {permission.name: permission for permission in db.query(Permission).all()}

    for name, definition in definitions.items():
        permission = existing_permissions.get(name)
        if permission is None:
            db.add(Permission(name=name, description=definition.description, area=definition.area))
            created += 1
            continue
        if permission.description != definition.description or permission.area != definition.area:
            permission.description = definition.description
            permission.area = definition.area
            updated += 1

    if prune_stale:
        for name, permission in existing_permissions.items():
            if name not in definitions:
                logger.warning("레지스트리에 없는 권한을 삭제합니다: %s", name)
                db.delete(permission)
                deleted += 1

    db.flush()
    permissions_by_name = {permission.name: permission for permission in db.query(Permission).all()}

    for role_name, configured_permissions in DEFAULT_ROLE_PERMISSIONS.items():
        role = db.query(Role).filter(Role.name == role_name).first()
        if role is None:
            continue
        target_names = definitions.keys() if configured_permissions == "*" else configured_permissions
        for permission in _permissions_for_names(permissions_by_name, target_names):
            if permission not in role.permissions:
                role.permissions.append(permission)
                assigned += 1

    db.commit()
    return {"created": created, "updated": updated, "deleted": deleted, "assigned": assigned}


def _permissions_for_names(permissions_by_name: Dict[str, Permission], names: Iterable[str]) -> List[Permission]:
    return [permissions_by_name[name] for name in names if name in permissions_by_name]
