"""RBAC 변경과 이력을 하나의 트랜잭션으로 실행하는 서비스."""

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable, List

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.repositories import RbacRepository
from core.schemas import PermissionSetDetail, RoleDetail, RoleGrantOutcome
from core.services.rbac_service import RbacServiceError
from core.services.rbac_triggers import (
    change_role_memberships,
    create_permission_set_with_history,
    create_role_with_effects,
    delete_permission_set_with_history,
    delete_role_with_history,
    update_permission_set_with_effects,
    update_role_with_effects,
)
from core.services.role_auto_matching import sync_role_holders_in_batches


ROLE_NOT_FOUND = "역할을 찾을 수 없습니다."
PERMISSION_SET_NOT_FOUND = "권한 세트를 찾을 수 없습니다."
ROLE_SCOPE_CONFLICT = "역할명 또는 조직 범위가 이미 사용 중입니다."
PERMISSION_SET_NAME_CONFLICT = "같은 이름의 권한 세트가 이미 있습니다."


@dataclass(frozen=True)
class RoleMutationResult:
    role: RoleDetail
    defer_status_only_backfill: bool


@dataclass(frozen=True)
class RoleHolderSyncResult:
    role_id: int
    processed_count: int
    granted_count: int
    revoked_count: int


@contextmanager
def _transaction(db: Session):
    """commit=False인 트리거 호출들을 기존 변경 트랜잭션으로 묶는다."""
    try:
        yield
    except Exception:
        db.rollback()
        raise
    db.commit()


def _is_status_only_role_scope(*, department_id, job_function_id, position_id, member_status):
    return member_status is not None and all(
        scope_id is None for scope_id in (department_id, job_function_id, position_id)
    )


class RbacMutationService:
    def __init__(self, db: Session, repository: RbacRepository):
        self.db = db
        self.repository = repository

    def change_role_memberships(
        self,
        *,
        user_ids: List[int],
        role_id: int,
        changed_by_id: int,
        revoke: bool,
    ) -> List[RoleGrantOutcome]:
        with _transaction(self.db):
            outcomes = change_role_memberships(
                self.db,
                repository=self.repository,
                user_ids=user_ids,
                role_id=role_id,
                changed_by_id=changed_by_id,
                revoke=revoke,
            )
            if outcomes is None:
                raise RbacServiceError(ROLE_NOT_FOUND, 404)
        return outcomes

    def create_role(self, *, values: dict, changed_by_id: int) -> RoleMutationResult:
        values = dict(values)
        defer_status_only_backfill = _is_status_only_role_scope(
            department_id=values.get("department_id"),
            job_function_id=values.get("job_function_id"),
            position_id=values.get("position_id"),
            member_status=values.get("member_status"),
        )
        try:
            with _transaction(self.db):
                role = create_role_with_effects(
                    self.db,
                    repository=self.repository,
                    values=values,
                    changed_by_id=changed_by_id,
                    sync_holders=not defer_status_only_backfill,
                )
        except IntegrityError as error:
            raise RbacServiceError(ROLE_SCOPE_CONFLICT, 409) from error
        return RoleMutationResult(role, defer_status_only_backfill)

    def update_role(
        self, role_id: int, *, values: dict, changed_by_id: int
    ) -> RoleMutationResult:
        values = dict(values)
        current = self.repository.get_role_detail(role_id)
        if current is None:
            raise RbacServiceError(ROLE_NOT_FOUND, 404)
        current_is_status_only = _is_status_only_role_scope(
            department_id=current.department_id,
            job_function_id=current.job_function_id,
            position_id=current.position_id,
            member_status=current.member_status,
        )
        target_is_status_only = _is_status_only_role_scope(
            department_id=values.get("department_id", current.department_id),
            job_function_id=values.get("job_function_id", current.job_function_id),
            position_id=values.get("position_id", current.position_id),
            member_status=values.get("member_status", current.member_status),
        )
        defer_status_only_backfill = current_is_status_only or target_is_status_only
        try:
            with _transaction(self.db):
                role = update_role_with_effects(
                    self.db,
                    repository=self.repository,
                    role_id=role_id,
                    values=values,
                    changed_by_id=changed_by_id,
                    sync_holders=not defer_status_only_backfill,
                )
                if role is None:
                    raise RbacServiceError(ROLE_NOT_FOUND, 404)
        except IntegrityError as error:
            raise RbacServiceError(ROLE_SCOPE_CONFLICT, 409) from error
        return RoleMutationResult(role, defer_status_only_backfill)

    def sync_role_holders(
        self,
        role_id: int,
        *,
        changed_by_id: int,
        session_factory: Callable[[], Session],
    ) -> RoleHolderSyncResult:
        role = self.repository.get_role_detail(role_id)
        if role is None:
            raise RbacServiceError(ROLE_NOT_FOUND, 404)
        if role.is_system:
            raise RbacServiceError("시스템 역할은 수동 재동기화할 수 없습니다.")

        # 배치 동기화는 기존과 같이 별도 세션에서 각 배치를 커밋한다.
        results = sync_role_holders_in_batches(
            session_factory,
            role_id=role_id,
            changed_by_id=changed_by_id,
            reason="관리자 역할 보유자 수동 재동기화",
        )
        return RoleHolderSyncResult(
            role_id=role_id,
            processed_count=len(results),
            granted_count=sum(len(result.granted_role_ids) for result in results),
            revoked_count=sum(len(result.revoked_role_ids) for result in results),
        )

    def delete_role(self, role_id: int, *, changed_by_id: int) -> None:
        with _transaction(self.db):
            deleted = delete_role_with_history(
                self.db,
                repository=self.repository,
                role_id=role_id,
                changed_by_id=changed_by_id,
            )
            if not deleted:
                raise RbacServiceError(ROLE_NOT_FOUND, 404)

    def create_permission_set(
        self, *, values: dict, changed_by_id: int
    ) -> PermissionSetDetail:
        try:
            with _transaction(self.db):
                item = create_permission_set_with_history(
                    self.db,
                    repository=self.repository,
                    values={**values, "created_by_id": changed_by_id},
                    changed_by_id=changed_by_id,
                )
        except IntegrityError as error:
            raise RbacServiceError(PERMISSION_SET_NAME_CONFLICT, 409) from error
        return item

    def update_permission_set(
        self, permission_set_id: int, *, values: dict, changed_by_id: int
    ) -> PermissionSetDetail:
        try:
            with _transaction(self.db):
                item = update_permission_set_with_effects(
                    self.db,
                    repository=self.repository,
                    permission_set_id=permission_set_id,
                    values=dict(values),
                    changed_by_id=changed_by_id,
                )
                if item is None:
                    raise RbacServiceError(PERMISSION_SET_NOT_FOUND, 404)
        except IntegrityError as error:
            raise RbacServiceError(PERMISSION_SET_NAME_CONFLICT, 409) from error
        return item

    def delete_permission_set(self, permission_set_id: int, *, changed_by_id: int) -> None:
        with _transaction(self.db):
            deleted = delete_permission_set_with_history(
                self.db,
                repository=self.repository,
                permission_set_id=permission_set_id,
                changed_by_id=changed_by_id,
            )
            if not deleted:
                raise RbacServiceError(PERMISSION_SET_NOT_FOUND, 404)
