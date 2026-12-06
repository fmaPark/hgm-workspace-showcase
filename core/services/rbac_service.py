from core.repositories import RBAC_UNSET, RbacRepository
from core.persistence.models import MemberStatus, ROLE_ELIGIBLE_MEMBER_STATUSES


class RbacServiceError(ValueError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


class RoleDeleteConflictError(RbacServiceError):
    def __init__(self, member_count: int):
        super().__init__("역할을 보유한 회원이 있어 삭제할 수 없습니다.", 409)
        self.member_count = member_count


class PermissionSetDeleteConflictError(RbacServiceError):
    def __init__(self, role_count: int):
        super().__init__("역할에서 사용 중인 권한 세트는 삭제할 수 없습니다.", 409)
        self.role_count = role_count


class RbacService:
    def __init__(self, repository: RbacRepository):
        self.repository = repository

    @staticmethod
    def _required(value, label: str):
        if not isinstance(value, str) or not value.strip():
            raise RbacServiceError(f"{label}은(는) 필수입니다.")

    def _find_org_scope_conflict(self, scope):
        """네 범위 필드가 정확히 같은 다른 역할을 찾는다.

        네 필드가 다 비면 자동 매칭 대상이 아닌 수동 부여 전용 역할이라 여러 개 존재할 수
        있다. 이때는 겹침 검사를 하지 않는다. ``member_status=None``은 조직 범위 전체에
        적용되는 와일드카드이고 상태 지정 역할은 그 위에 권한을 더하는 역할이므로, 같은
        조직 범위의 와일드카드 역할과 상태 지정 역할이 함께 존재하는 것을 허용한다.
        """
        if all(value is None for value in scope.values()):
            return None
        return self.repository.find_role_by_org_scope(**scope)

    def _validate_unique_name(self, name, *, exclude_role_id=None):
        """역할명은 DB에서 unique다. IntegrityError로 넘어가기 전에 먼저 잡는다."""
        conflict = self.repository.find_role_by_name(name)
        if conflict and conflict.id != exclude_role_id:
            raise RbacServiceError(f"같은 이름의 역할 '{conflict.name}'이(가) 이미 있습니다.", 409)

    def _validate_permission_set_ids(self, permission_set_ids):
        if not permission_set_ids:
            raise RbacServiceError("권한 세트를 하나 이상 선택해야 합니다.")
        if len(set(permission_set_ids)) != len(permission_set_ids):
            raise RbacServiceError("권한 세트 ID는 중복될 수 없습니다.")
        # 역할이 연결하는 동안 권한 세트가 삭제되지 않도록 존재 확인과 잠금을 함께 한다.
        existing = set(self.repository.lock_permission_sets(permission_set_ids))
        missing = [item for item in permission_set_ids if item not in existing]
        if missing:
            raise RbacServiceError(f"존재하지 않는 권한 세트입니다: {missing}", 404)

    def _validate_permission_ids(self, permission_ids):
        if permission_ids is None:
            return
        if len(set(permission_ids)) != len(permission_ids):
            raise RbacServiceError("권한 ID는 중복될 수 없습니다.")
        missing = self.repository.missing_permission_ids(permission_ids)
        if missing:
            raise RbacServiceError(f"존재하지 않는 권한입니다: {missing}", 404)

    @staticmethod
    def _validate_member_status_scope(member_status):
        if member_status is None or member_status is RBAC_UNSET:
            return
        try:
            normalized = MemberStatus(member_status)
        except (TypeError, ValueError):
            raise RbacServiceError("유효하지 않은 회원 상태입니다.")
        if normalized not in ROLE_ELIGIBLE_MEMBER_STATUSES:
            raise RbacServiceError("탈퇴 상태는 자동 역할 연결 대상이 아닙니다.")

    def create_role(self, *, commit=True, **values):
        if isinstance(values.get("name"), str):
            values["name"] = values["name"].strip()
        if isinstance(values.get("description"), str):
            values["description"] = values["description"].strip()
        self._required(values.get("name"), "역할명")
        self._required(values.get("description"), "설명")
        self._validate_permission_set_ids(values.get("permission_set_ids"))
        self._validate_member_status_scope(values.get("member_status"))
        self._validate_unique_name(values["name"])
        conflict = self._find_org_scope_conflict({
            "department_id": values.get("department_id"),
            "job_function_id": values.get("job_function_id"),
            "position_id": values.get("position_id"),
            "member_status": values.get("member_status"),
        })
        if conflict:
            raise RbacServiceError(f"같은 조직 범위의 역할 '{conflict.name}'이(가) 이미 있습니다.", 409)
        return self.repository.create_role(**values, commit=commit)

    def update_role(self, role_id: int, *, commit=True, **values):
        for field in ("name", "description"):
            if isinstance(values.get(field), str):
                values[field] = values[field].strip()
        current = self.repository.get_role_detail(role_id)
        if current is None:
            return None
        if current.is_system:
            raise RbacServiceError("시스템 역할은 수정할 수 없습니다.")
        # 조직 범위를 "전체"로 비우는 요청과 생략을 구분하기 위해 기존 3필드는 모두 받는다.
        # member_status는 기존 API 호출자가 생략하면 현재 값을 보존하고, null을 보내면 전체로 비운다.
        required_update_fields = {"department_id", "job_function_id", "position_id", "permission_set_ids"}
        if not required_update_fields.issubset(values):
            raise RbacServiceError("역할 수정에는 조직 범위와 권한 세트를 모두 입력해야 합니다.")
        scope = {
            "department_id": current.department_id,
            "job_function_id": current.job_function_id,
            "position_id": current.position_id,
            "member_status": current.member_status,
        }
        for field in scope:
            if values.get(field, RBAC_UNSET) is not RBAC_UNSET:
                scope[field] = values[field]
        if values.get("description", RBAC_UNSET) is not RBAC_UNSET:
            self._required(values["description"], "설명")
        self._validate_permission_set_ids(values.get("permission_set_ids"))
        self._validate_member_status_scope(values.get("member_status", RBAC_UNSET))
        if values.get("name", RBAC_UNSET) is not RBAC_UNSET:
            self._required(values["name"], "역할명")
            self._validate_unique_name(values["name"], exclude_role_id=role_id)
        conflict = self._find_org_scope_conflict(scope)
        if conflict and conflict.id != role_id:
            raise RbacServiceError(f"같은 조직 범위의 역할 '{conflict.name}'이(가) 이미 있습니다.", 409)
        return self.repository.update_role(role_id, **values, commit=commit)

    def delete_role(self, role_id: int, *, commit=True):
        # 보유자 수 검사와 삭제 사이에 역할 부여가 끼어들지 못하도록 row를 먼저 잠근다.
        current = self.repository.lock_role(role_id)
        if current is None:
            return False
        if current.is_system:
            raise RbacServiceError("시스템 역할은 삭제할 수 없습니다.")
        member_count = self.repository.count_role_members(role_id)
        if member_count:
            raise RoleDeleteConflictError(member_count)
        return self.repository.delete_role(role_id, commit=commit)

    def create_permission_set(self, *, commit=True, **values):
        for field in ("name", "description"):
            if isinstance(values.get(field), str):
                values[field] = values[field].strip()
        self._required(values.get("name"), "권한 세트명")
        self._required(values.get("description"), "설명")
        self._validate_permission_ids(values.get("permission_ids", []))
        return self.repository.create_permission_set(**values, commit=commit)

    def update_permission_set(self, permission_set_id: int, *, commit=True, **values):
        for field in ("name", "description"):
            if isinstance(values.get(field), str):
                values[field] = values[field].strip()
        if values.get("name", RBAC_UNSET) is not RBAC_UNSET:
            self._required(values["name"], "권한 세트명")
        if values.get("description", RBAC_UNSET) is not RBAC_UNSET:
            self._required(values["description"], "설명")
        if values.get("permission_ids", RBAC_UNSET) is not RBAC_UNSET:
            self._validate_permission_ids(values["permission_ids"])
        return self.repository.update_permission_set(permission_set_id, **values, commit=commit)

    def delete_permission_set(self, permission_set_id: int, *, commit=True):
        # 사용 중인 역할 수를 세기 전에 잠가야 새 역할 연결이 FK 오류가 아닌 409로 걸린다.
        if self.repository.lock_permission_set(permission_set_id) is None:
            return False
        role_count = self.repository.count_roles_using_permission_set(permission_set_id)
        if role_count:
            raise PermissionSetDeleteConflictError(role_count)
        return self.repository.delete_permission_set(permission_set_id, commit=commit)
