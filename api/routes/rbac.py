from dataclasses import asdict
from typing import Dict, List, Optional

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session

from api import auth, schemas
from core import get_rbac_repo
from core.persistence.database import SessionLocal, get_db
from core.persistence.models import MemberStatus
from core.services import (
    PermissionSetDeleteConflictError,
    RbacServiceError,
    RoleDeleteConflictError,
)
from core.services.permission_catalog import build_permission_catalog
from core.services.rbac_mutation_service import (
    PERMISSION_SET_NOT_FOUND,
    ROLE_NOT_FOUND,
    RbacMutationService,
)
from core.services.role_auto_matching import sync_role_holders_in_batches

router = APIRouter()


def _raise_service_error(error: RbacServiceError):
    raise HTTPException(status_code=error.status_code, detail=str(error))


def _conflict_response(error: RbacServiceError, **extra) -> JSONResponse:
    """삭제 충돌은 남은 참조 개수를 함께 실어 보내므로 평평한 본문으로 응답한다."""
    return JSONResponse(status_code=error.status_code, content={"detail": str(error), **extra})


def _permission_endpoint_index(routes) -> Dict[str, List[str]]:
    index: Dict[str, List[str]] = {}
    for route in routes:
        if not isinstance(route, APIRoute):
            continue
        security = (route.openapi_extra or {}).get("security", [])
        for requirement in security:
            for permission in requirement.get("bearerAuth", []):
                for method in sorted(route.methods or []):
                    index.setdefault(permission, []).append(f"{method} {route.path}")
    return index


@router.get(
    "/roles",
    response_model=schemas.RoleSummaryListResponse,
    summary="역할 목록 조회",
    description="역할 목록을 조회합니다. 부서/직무/직책/회원 상태로 필터링할 수 있습니다.",
    openapi_extra={"security": [{"bearerAuth": ["rbac:read"]}]},
)
def list_roles(
    department_id: Optional[int] = Query(None),
    job_function_id: Optional[int] = Query(None),
    position_id: Optional[int] = Query(None),
    member_status: Optional[MemberStatus] = Query(None),
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(auth.has_permission("rbac:read")),
):
    repo = get_rbac_repo(db)
    return {
        "items": repo.list_roles(
            department_id=department_id,
            job_function_id=job_function_id,
            position_id=position_id,
            member_status=member_status,
            # 시스템 역할도 카탈로그에 노출한다. 수정·삭제·부여 차단은 서비스 계층이 맡는다.
            include_system=True,
        )
    }


@router.get(
    "/roles/{role_id}",
    response_model=schemas.RoleDetailResponse,
    summary="역할 상세 조회",
    description="역할의 조직 범위·권한 세트와 함께 보유 회원 목록을 페이지 단위로 조회합니다.",
    openapi_extra={"security": [{"bearerAuth": ["rbac:read"]}]},
)
def get_role(
    role_id: int,
    member_page: int = Query(1, ge=1),
    member_limit: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(auth.has_permission("rbac:read")),
):
    repo = get_rbac_repo(db)
    role = repo.get_role_detail(role_id)
    if role is None:
        raise HTTPException(status_code=404, detail=ROLE_NOT_FOUND)
    members = repo.list_role_members(role_id, page=member_page, limit=member_limit)
    return schemas.RoleDetailResponse(
        **asdict(role),
        members=members["items"],
        member_page=member_page,
        member_limit=member_limit,
        member_total_pages=members["total_pages"],
    )


@router.get(
    "/roles/{role_id}/members",
    response_model=schemas.RoleMemberListResponse,
    summary="역할 보유 회원 조회",
    description="특정 역할을 보유한 회원 목록을 페이지 단위로 조회합니다.",
    openapi_extra={"security": [{"bearerAuth": ["rbac:read"]}]},
)
def list_role_members(
    role_id: int,
    page: int = Query(1, ge=1),
    limit: int = Query(5, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(auth.has_permission("rbac:read")),
):
    repo = get_rbac_repo(db)
    if repo.get_role_detail(role_id) is None:
        raise HTTPException(status_code=404, detail=ROLE_NOT_FOUND)
    return repo.list_role_members(role_id, page=page, limit=limit)


@router.post(
    "/roles/{role_id}/members",
    response_model=schemas.RoleGrantResultResponse,
    summary="역할 부여",
    description="여러 회원에게 역할을 수동 부여하고 회원별 처리 결과를 반환합니다.",
    openapi_extra={"security": [{"bearerAuth": ["rbac:assign"]}]},
)
def grant_role_members(
    role_id: int,
    request: schemas.RoleMemberGrantRequest,
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(auth.has_permission("rbac:assign")),
):
    service = RbacMutationService(db, get_rbac_repo(db))
    try:
        outcomes = service.change_role_memberships(
            user_ids=request.user_ids,
            role_id=role_id,
            changed_by_id=current_user.id,
            revoke=False,
        )
    except RbacServiceError as error:
        _raise_service_error(error)
    return {"items": outcomes}


@router.post(
    "/roles/{role_id}/members/revoke",
    response_model=schemas.RoleGrantResultResponse,
    summary="역할 일괄 회수",
    description="여러 회원에게서 역할을 회수하고 회원별 처리 결과를 반환합니다.",
    openapi_extra={"security": [{"bearerAuth": ["rbac:assign"]}]},
)
def revoke_role_members(
    role_id: int,
    request: schemas.RoleMemberRevokeRequest,
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(auth.has_permission("rbac:assign")),
):
    service = RbacMutationService(db, get_rbac_repo(db))
    try:
        outcomes = service.change_role_memberships(
            user_ids=request.user_ids,
            role_id=role_id,
            changed_by_id=current_user.id,
            revoke=True,
        )
    except RbacServiceError as error:
        _raise_service_error(error)
    return {"items": outcomes}


@router.delete(
    "/roles/{role_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="역할 회수",
    description="특정 회원에게서 역할을 회수합니다.",
    openapi_extra={"security": [{"bearerAuth": ["rbac:assign"]}]},
)
def revoke_role_member(
    role_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(auth.has_permission("rbac:assign")),
):
    service = RbacMutationService(db, get_rbac_repo(db))
    try:
        service.change_role_memberships(
            user_ids=[user_id],
            role_id=role_id,
            changed_by_id=current_user.id,
            revoke=True,
        )
    except RbacServiceError as error:
        _raise_service_error(error)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/roles",
    response_model=schemas.RoleDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="역할 생성",
    description="선택한 소속·직무·직책·회원 상태 범위로 역할을 생성하고 조건이 맞는 회원에게 자동 부여합니다. 비운 항목은 전체로 취급하며, 네 항목을 모두 비우면 수동 부여 전용 역할이 됩니다.",
    openapi_extra={"security": [{"bearerAuth": ["rbac:manage_roles"]}]},
)
def create_role(
    request: schemas.RoleCreateRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(auth.has_permission("rbac:manage_roles")),
):
    service = RbacMutationService(db, get_rbac_repo(db))
    try:
        result = service.create_role(
            values=request.model_dump(), changed_by_id=current_user.id
        )
    except RbacServiceError as error:
        _raise_service_error(error)
    if result.defer_status_only_backfill:
        background_tasks.add_task(
            sync_role_holders_in_batches,
            SessionLocal,
            role_id=result.role.id,
            changed_by_id=current_user.id,
        )
    return result.role


@router.patch(
    "/roles/{role_id}",
    response_model=schemas.RoleDetailResponse,
    summary="역할 수정",
    description="역할의 조직 범위와 권한 세트를 수정하고 보유 회원의 유효 권한을 다시 계산합니다.",
    openapi_extra={"security": [{"bearerAuth": ["rbac:manage_roles"]}]},
)
def update_role(
    role_id: int,
    request: schemas.RoleUpdateRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(auth.has_permission("rbac:manage_roles")),
):
    service = RbacMutationService(db, get_rbac_repo(db))
    try:
        result = service.update_role(
            role_id,
            values=request.model_dump(exclude_unset=True),
            changed_by_id=current_user.id,
        )
    except RbacServiceError as error:
        _raise_service_error(error)
    if result.defer_status_only_backfill:
        background_tasks.add_task(
            sync_role_holders_in_batches,
            SessionLocal,
            role_id=result.role.id,
            changed_by_id=current_user.id,
            reason="역할 수정 회원 상태 역할 백필",
        )
    return result.role


@router.post(
    "/roles/{role_id}/sync-holders",
    response_model=schemas.RoleHolderSyncResponse,
    summary="역할 보유자 수동 재동기화",
    description=(
        "역할의 현재 조직·회원 상태 조건을 기준으로 AUTO 보유자를 배치 재계산합니다. "
        "역할 생성·수정 후 백그라운드 백필이 중단된 경우 같은 요청을 반복해 복구할 수 있습니다."
    ),
    openapi_extra={"security": [{"bearerAuth": ["rbac:manage_roles"]}]},
)
def sync_role_holders(
    role_id: int,
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(auth.has_permission("rbac:manage_roles")),
):
    service = RbacMutationService(db, get_rbac_repo(db))
    try:
        result = service.sync_role_holders(
            role_id, changed_by_id=current_user.id, session_factory=SessionLocal
        )
    except RbacServiceError as error:
        _raise_service_error(error)
    return schemas.RoleHolderSyncResponse(**asdict(result))


@router.delete(
    "/roles/{role_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="역할 삭제",
    description="역할을 삭제합니다. 보유 회원이 남아 있으면 409로 거절합니다.",
    responses={409: {"model": schemas.RoleDeleteConflictResponse}},
    openapi_extra={"security": [{"bearerAuth": ["rbac:manage_roles"]}]},
)
def delete_role(
    role_id: int,
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(auth.has_permission("rbac:manage_roles")),
):
    service = RbacMutationService(db, get_rbac_repo(db))
    try:
        service.delete_role(role_id, changed_by_id=current_user.id)
    except RoleDeleteConflictError as error:
        return _conflict_response(error, member_count=error.member_count)
    except RbacServiceError as error:
        _raise_service_error(error)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/permission-sets",
    response_model=schemas.PermissionSetListResponse,
    summary="권한 세트 목록 조회",
    description="권한 세트 목록을 조회합니다. 이름으로 검색할 수 있습니다.",
    openapi_extra={"security": [{"bearerAuth": ["rbac:read"]}]},
)
def list_permission_sets(
    q: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(auth.has_permission("rbac:read")),
):
    repo = get_rbac_repo(db)
    return {"items": repo.list_permission_sets(q=q)}


@router.get(
    "/permission-sets/{permission_set_id}",
    response_model=schemas.PermissionSetDetailResponse,
    summary="권한 세트 상세 조회",
    description="권한 세트에 포함된 개별 권한 목록과 생성 정보를 조회합니다.",
    openapi_extra={"security": [{"bearerAuth": ["rbac:read"]}]},
)
def get_permission_set(
    permission_set_id: int,
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(auth.has_permission("rbac:read")),
):
    repo = get_rbac_repo(db)
    item = repo.get_permission_set(permission_set_id)
    if item is None:
        raise HTTPException(status_code=404, detail=PERMISSION_SET_NOT_FOUND)
    return item


@router.post(
    "/permission-sets",
    response_model=schemas.PermissionSetDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="권한 세트 생성",
    description="역할에 부여할 권한 묶음을 생성합니다.",
    openapi_extra={"security": [{"bearerAuth": ["rbac:manage_permission_sets"]}]},
)
def create_permission_set(
    request: schemas.PermissionSetCreateRequest,
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(auth.has_permission("rbac:manage_permission_sets")),
):
    service = RbacMutationService(db, get_rbac_repo(db))
    try:
        item = service.create_permission_set(
            values=request.model_dump(), changed_by_id=current_user.id
        )
    except RbacServiceError as error:
        _raise_service_error(error)
    return item


@router.patch(
    "/permission-sets/{permission_set_id}",
    response_model=schemas.PermissionSetDetailResponse,
    summary="권한 세트 수정",
    description="권한 세트의 구성을 수정하고 이를 사용하는 역할 보유자의 유효 권한을 다시 계산합니다.",
    openapi_extra={"security": [{"bearerAuth": ["rbac:manage_permission_sets"]}]},
)
def update_permission_set(
    permission_set_id: int,
    request: schemas.PermissionSetUpdateRequest,
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(auth.has_permission("rbac:manage_permission_sets")),
):
    service = RbacMutationService(db, get_rbac_repo(db))
    try:
        item = service.update_permission_set(
            permission_set_id,
            values=request.model_dump(exclude_unset=True),
            changed_by_id=current_user.id,
        )
    except RbacServiceError as error:
        _raise_service_error(error)
    return item


@router.delete(
    "/permission-sets/{permission_set_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="권한 세트 삭제",
    description="권한 세트를 삭제합니다. 사용 중인 역할이 남아 있으면 409로 거절합니다.",
    responses={409: {"model": schemas.PermissionSetDeleteConflictResponse}},
    openapi_extra={"security": [{"bearerAuth": ["rbac:manage_permission_sets"]}]},
)
def delete_permission_set(
    permission_set_id: int,
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(auth.has_permission("rbac:manage_permission_sets")),
):
    service = RbacMutationService(db, get_rbac_repo(db))
    try:
        service.delete_permission_set(permission_set_id, changed_by_id=current_user.id)
    except PermissionSetDeleteConflictError as error:
        return _conflict_response(error, role_count=error.role_count)
    except RbacServiceError as error:
        _raise_service_error(error)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/permissions/catalog",
    response_model=schemas.PermissionCatalogResponse,
    summary="권한 카탈로그 조회",
    description="레지스트리에 정의된 권한을 영역별로 묶어, 각 권한이 지키는 엔드포인트와 함께 조회합니다.",
    openapi_extra={"security": [{"bearerAuth": ["rbac:read"]}]},
)
def get_permission_catalog(
    request: Request,
    q: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(auth.has_permission("rbac:read")),
):
    repo = get_rbac_repo(db)
    return {
        "groups": build_permission_catalog(
            repo.list_permission_catalog_entries(),
            _permission_endpoint_index(request.app.routes),
            q=q,
        )
    }


@router.get(
    "/history",
    response_model=schemas.PermissionChangeHistoryListResponse,
    summary="권한 변경 이력 조회",
    description="권한 변경 이력을 최신순으로 조회합니다. 대상 사용자 또는 역할로 필터링할 수 있습니다.",
    openapi_extra={"security": [{"bearerAuth": ["rbac:read_history"]}]},
)
def list_permission_change_history(
    user_id: Optional[int] = Query(None),
    role_id: Optional[int] = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: schemas.User = Depends(auth.has_permission("rbac:read_history")),
):
    repo = get_rbac_repo(db)
    return repo.list_permission_change_history(
        target_user_id=user_id,
        role_id=role_id,
        page=page,
        limit=limit,
    )
