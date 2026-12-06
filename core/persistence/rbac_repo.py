from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session, selectinload

from core.persistence.models import (
    Permission as DbPermission,
    PermissionChangeHistory as DbPermissionChangeHistory,
    PermissionSet as DbPermissionSet,
    ROLE_ELIGIBLE_MEMBER_STATUSES,
    Role as DbRole,
    User as DbUser,
    UserOrganizationAssignment,
    Department as DbDepartment,
    DepartmentType as DbDepartmentType,
    UserRoleExclusion,
    role_permission_sets,
    user_roles,
)
from core.persistence.department_repo import PostgresDepartmentRepository
from core.repositories import RBAC_UNSET, RbacRepository
from core.schemas import (
    MeetingScope,
    Permission,
    PermissionCatalogItem,
    PermissionChangeHistoryItem,
    PermissionSetDetail,
    PermissionSetSummary,
    RoleDetail,
    RoleGrantOutcome,
    RoleMember,
    RoleMemberAssignment,
    RoleSummary,
)

# 직책이 없는 행을 정렬에서 항상 뒤로 보내기 위한 상한값.
_UNRANKED_POSITION_LEVEL = 2**31 - 1


def _paginated(items: List[Any], total: int, page: int, limit: int) -> Dict[str, Any]:
    return {
        "items": items,
        "total": total,
        "page": page,
        "limit": limit,
        "total_pages": (total + limit - 1) // limit if limit > 0 else 0,
    }


class PostgresRbacRepository(RbacRepository):
    def __init__(self, session: Session):
        self.session = session

    def missing_permission_ids(self, permission_ids):
        ids = sorted(set(permission_ids or []))
        if not ids:
            return []
        existing = set(
            self.session.execute(select(DbPermission.id).where(DbPermission.id.in_(ids))).scalars()
        )
        return [permission_id for permission_id in ids if permission_id not in existing]

    def _role_query(self):
        return select(DbRole).options(
            selectinload(DbRole.permission_sets).selectinload(DbPermissionSet.permissions),
            selectinload(DbRole.permissions),
            selectinload(DbRole.department),
            selectinload(DbRole.job_function),
            selectinload(DbRole.position),
        )

    def _department_hierarchy_names(self, department: Optional[DbDepartment]) -> Dict[DbDepartmentType, Optional[str]]:
        """연결 부서의 조상 체인에서 본부/팀/파트 이름을 뽑는다. 순환 참조가 있어도 멈춘다."""
        names: Dict[DbDepartmentType, Optional[str]] = {
            DbDepartmentType.HEADQUARTERS: None,
            DbDepartmentType.TEAM: None,
            DbDepartmentType.PART: None,
        }
        seen: set = set()
        node = department
        while node is not None and node.id not in seen:
            seen.add(node.id)
            if node.type in names and names[node.type] is None:
                names[node.type] = node.name
            node = node.parent
        return names

    def _role_summary(self, role: DbRole) -> RoleSummary:
        direct_permissions = sorted(role.permissions, key=lambda permission: permission.name)
        hierarchy = self._department_hierarchy_names(role.department)
        return RoleSummary(
            id=role.id,
            name=role.name,
            description=role.description,
            is_system=role.is_system,
            department_id=role.department_id,
            department_name=role.department.name if role.department else None,
            department_hq_name=hierarchy[DbDepartmentType.HEADQUARTERS],
            department_team_name=hierarchy[DbDepartmentType.TEAM],
            department_part_name=hierarchy[DbDepartmentType.PART],
            job_function_id=role.job_function_id,
            job_function_name=role.job_function.name if role.job_function else None,
            position_id=role.position_id,
            position_name=role.position.name if role.position else None,
            position_level=role.position.level if role.position else None,
            member_status=role.member_status.value if role.member_status else None,
            permission_set_ids=[item.id for item in sorted(role.permission_sets, key=lambda item: item.name)],
            permission_set_names=[item.name for item in sorted(role.permission_sets, key=lambda item: item.name)],
            direct_permission_ids=[permission.id for permission in direct_permissions],
            direct_permission_names=[permission.name for permission in direct_permissions],
            meeting_scope=role.meeting_scope,
        )

    def _department_sort_paths(self, department_ids: Iterable[int]) -> Dict[int, tuple]:
        department_ids = set(department_ids)
        if not department_ids:
            return {}
        # 역할이 없는 상위 부서도 포함해 조직도 경로를 한 번에 읽는다.
        departments = {
            department.id: department
            for department in self.session.execute(
                select(DbDepartment.id, DbDepartment.parent_id, DbDepartment.order_index)
            ).all()
        }
        paths = {}
        for department_id in department_ids:
            department = departments.get(department_id)
            if department is None:
                continue
            path = []
            seen = set()
            while department is not None and department.id not in seen:
                seen.add(department.id)
                # 조직도와 동일하게 형제 부서는 order_index, ID 순으로 배치한다.
                path.append((department.order_index or 0, department.id))
                department = departments.get(department.parent_id)
            paths[department_id] = tuple(reversed(path))
        return paths

    def list_roles(self, *, department_id=None, job_function_id=None, position_id=None, member_status=None, include_system=False):
        statement = self._role_query()
        if not include_system:
            statement = statement.where(DbRole.is_system.is_(False))
        if department_id is not None:
            # 본부만 고른 경우에도 하위 팀·파트에 매인 역할이 나와야 한다 (회의록 목록과 동일)
            department_ids = PostgresDepartmentRepository(self.session).list_descendant_department_ids(
                department_id
            )
            statement = statement.where(DbRole.department_id.in_(department_ids))
        if job_function_id is not None:
            statement = statement.where(DbRole.job_function_id == job_function_id)
        if position_id is not None:
            statement = statement.where(DbRole.position_id == position_id)
        if member_status is not None:
            statement = statement.where(DbRole.member_status == member_status)
        roles = self.session.execute(statement).scalars().all()
        department_paths = self._department_sort_paths(
            role.department_id for role in roles if role.department_id is not None
        )
        roles.sort(
            key=lambda role: (
                role.department_id not in department_paths,
                department_paths.get(role.department_id, ()),
                role.position.level if role.position else _UNRANKED_POSITION_LEVEL,
                role.job_function.name if role.job_function else "",
                role.position.name if role.position else "",
                role.name,
                role.id,
            )
        )
        return [self._role_summary(role) for role in roles]

    def get_role_detail(self, role_id: int) -> Optional[RoleDetail]:
        role = self.session.execute(self._role_query().where(DbRole.id == role_id)).scalar_one_or_none()
        if role is None:
            return None
        return RoleDetail(**vars(self._role_summary(role)), member_count=self.count_role_members(role_id))

    def lock_role(self, role_id: int) -> Optional[RoleSummary]:
        """역할 row를 FOR UPDATE로 잠그고 요약을 돌려준다.

        보유자 수를 세기 전에 잠가야 검사와 삭제 사이에 역할 부여가 끼어들지 않는다.
        user_roles FK 삽입의 KEY SHARE와도 충돌해야 AUTO/MANUAL 부여와 삭제가 직렬화된다.
        """
        role = self.session.execute(
            self._role_query().where(DbRole.id == role_id).with_for_update(of=DbRole)
        ).scalar_one_or_none()
        return self._role_summary(role) if role else None

    def find_role_by_name(self, name: str) -> Optional[RoleSummary]:
        role = self.session.execute(
            self._role_query().where(DbRole.name == name)
        ).scalar_one_or_none()
        return self._role_summary(role) if role else None

    def find_role_by_org_scope(self, *, department_id, job_function_id, position_id, member_status):
        scope = (
            (DbRole.department_id, department_id),
            (DbRole.job_function_id, job_function_id),
            (DbRole.position_id, position_id),
            (DbRole.member_status, member_status),
        )
        # 배포된 DB에 남아 있을 수 있는 레거시 중복 row 때문에 500이 나지 않도록 first()를 쓴다.
        role = self.session.execute(
            self._role_query().where(
                DbRole.is_system.is_(False),
                *(column.is_(None) if value is None else column == value for column, value in scope),
            ).order_by(DbRole.id)
        ).scalars().first()
        return self._role_summary(role) if role else None

    def count_role_members(self, role_id: int) -> int:
        return self.session.execute(
            select(func.count()).select_from(user_roles).where(user_roles.c.role_id == role_id)
        ).scalar_one()

    def count_roles_in_departments(self, department_ids: Iterable[int]) -> int:
        ids = list(department_ids)
        if not ids:
            return 0
        return self.session.execute(
            select(func.count(DbRole.id)).where(DbRole.department_id.in_(ids))
        ).scalar_one()

    def list_role_members(self, role_id: int, *, page: int, limit: int):
        base = (
            select(DbUser, user_roles.c.source, user_roles.c.granted_at)
            .join(user_roles, user_roles.c.user_id == DbUser.id)
            .options(
                selectinload(DbUser.organization_assignments).selectinload(UserOrganizationAssignment.department),
                selectinload(DbUser.organization_assignments).selectinload(UserOrganizationAssignment.job_function),
                selectinload(DbUser.organization_assignments).selectinload(UserOrganizationAssignment.position),
            )
            .where(user_roles.c.role_id == role_id)
        )
        total = self.count_role_members(role_id)
        rows = self.session.execute(
            base.order_by(DbUser.username.desc(), DbUser.id.desc()).offset((page - 1) * limit).limit(limit)
        ).all()
        items = []
        for user, member_source, member_granted_at in rows:
            assignments = sorted(
                user.organization_assignments,
                key=lambda assignment: (
                    not (user.primary_assignment_id == assignment.id),
                    assignment.department.name if assignment.department else "",
                    assignment.position.level if assignment.position else _UNRANKED_POSITION_LEVEL,
                    assignment.id,
                ),
            )
            items.append(
                RoleMember(
                    user_id=user.id,
                    username=user.username,
                    source=member_source,
                    granted_at=member_granted_at,
                    organization_assignments=[
                        RoleMemberAssignment(
                            assignment_id=assignment.id,
                            department_id=assignment.department_id,
                            department_name=assignment.department.name if assignment.department else "",
                            job_function_id=assignment.job_function_id,
                            job_function_name=assignment.job_function.name if assignment.job_function else "",
                            position_id=assignment.position_id,
                            position_name=assignment.position.name if assignment.position else "",
                            is_primary=user.primary_assignment_id == assignment.id,
                        )
                        for assignment in assignments
                    ],
                )
            )
        return _paginated(items, total, page, limit)

    def create_role(
        self,
        *,
        name,
        description,
        department_id,
        job_function_id,
        position_id,
        permission_set_ids,
        meeting_scope,
        member_status=None,
        commit=True,
    ):
        permission_sets = list(
            self.session.execute(
                select(DbPermissionSet).where(DbPermissionSet.id.in_(permission_set_ids))
            ).scalars()
        )
        role = DbRole(
            name=name,
            description=description,
            department_id=department_id,
            job_function_id=job_function_id,
            position_id=position_id,
            member_status=member_status,
            permission_sets=permission_sets,
            meeting_scope=MeetingScope(meeting_scope).value,
        )
        self.session.add(role)
        self._finish(role, commit)
        return self.get_role_detail(role.id)

    def update_role(
        self,
        role_id: int,
        *,
        name=RBAC_UNSET,
        description=RBAC_UNSET,
        department_id=RBAC_UNSET,
        job_function_id=RBAC_UNSET,
        position_id=RBAC_UNSET,
        member_status=RBAC_UNSET,
        permission_set_ids=RBAC_UNSET,
        meeting_scope=RBAC_UNSET,
        commit=True,
    ):
        role = self.session.execute(
            select(DbRole).where(DbRole.id == role_id).with_for_update(key_share=True)
        ).scalar_one_or_none()
        if role is None:
            return None
        for field, value in {
            "name": name,
            "description": description,
            "department_id": department_id,
            "job_function_id": job_function_id,
            "position_id": position_id,
            "member_status": member_status,
        }.items():
            if value is not RBAC_UNSET:
                setattr(role, field, value)
        if permission_set_ids is not RBAC_UNSET:
            role.permission_sets = list(
                self.session.execute(
                    select(DbPermissionSet).where(DbPermissionSet.id.in_(permission_set_ids))
                ).scalars()
            )
        if meeting_scope is not RBAC_UNSET:
            role.meeting_scope = MeetingScope(meeting_scope).value
        self._finish(role, commit)
        return self.get_role_detail(role.id)

    def delete_role(self, role_id: int, *, commit=True) -> bool:
        role = self.session.execute(
            select(DbRole).where(DbRole.id == role_id).with_for_update()
        ).scalar_one_or_none()
        if role is None:
            return False
        self.session.execute(
            update(DbPermissionChangeHistory)
            .where(DbPermissionChangeHistory.role_id == role_id)
            .values(role_id=None)
        )
        self.session.delete(role)
        self._finish(None, commit)
        return True

    def _permission_set_summary(self, item: DbPermissionSet) -> PermissionSetSummary:
        return PermissionSetSummary(
            id=item.id,
            name=item.name,
            description=item.description,
            permission_count=len(item.permissions),
            role_count=len(item.roles),
        )

    def _permission_set_query(self):
        return select(DbPermissionSet).options(
            selectinload(DbPermissionSet.permissions), selectinload(DbPermissionSet.roles)
        )

    def list_permission_sets(self, *, q=None):
        statement = self._permission_set_query()
        if q:
            statement = statement.where(DbPermissionSet.name.ilike(f"%{q}%"))
        items = self.session.execute(statement.order_by(DbPermissionSet.name)).scalars().all()
        return [self._permission_set_summary(item) for item in items]

    def get_permission_set(self, permission_set_id: int):
        item = self.session.execute(
            self._permission_set_query().where(DbPermissionSet.id == permission_set_id)
        ).scalar_one_or_none()
        if item is None:
            return None
        summary = self._permission_set_summary(item)
        permissions = sorted(item.permissions, key=lambda permission: permission.name)
        return PermissionSetDetail(
            **vars(summary),
            permission_ids=[permission.id for permission in permissions],
            permissions=[Permission(id=p.id, name=p.name, description=p.description) for p in permissions],
            created_by_id=item.created_by_id,
            created_at=item.created_at,
            updated_at=item.updated_at,
        )

    def create_permission_set(self, *, name, description, permission_ids, created_by_id, commit=True):
        permissions = list(
            self.session.execute(select(DbPermission).where(DbPermission.id.in_(permission_ids))).scalars()
        )
        item = DbPermissionSet(
            name=name,
            description=description,
            created_by_id=created_by_id,
            permissions=permissions,
        )
        self.session.add(item)
        self._finish(item, commit)
        return self.get_permission_set(item.id)

    def update_permission_set(
        self,
        permission_set_id: int,
        *,
        name=RBAC_UNSET,
        description=RBAC_UNSET,
        permission_ids=RBAC_UNSET,
        commit=True,
    ):
        item = self.session.get(DbPermissionSet, permission_set_id)
        if item is None:
            return None
        if name is not RBAC_UNSET:
            item.name = name
        if description is not RBAC_UNSET:
            item.description = description
        if permission_ids is not RBAC_UNSET:
            item.permissions = list(
                self.session.execute(select(DbPermission).where(DbPermission.id.in_(permission_ids))).scalars()
            )
        self._finish(item, commit)
        return self.get_permission_set(item.id)

    def delete_permission_set(self, permission_set_id: int, *, commit=True) -> bool:
        item = self.session.execute(
            select(DbPermissionSet).where(DbPermissionSet.id == permission_set_id).with_for_update()
        ).scalar_one_or_none()
        if item is None:
            return False
        self.session.execute(
            update(DbPermissionChangeHistory)
            .where(DbPermissionChangeHistory.permission_set_id == permission_set_id)
            .values(permission_set_id=None)
        )
        self.session.delete(item)
        self._finish(None, commit)
        return True

    def lock_permission_set(self, permission_set_id: int) -> Optional[PermissionSetSummary]:
        """권한 세트 row를 FOR UPDATE로 잠그고 요약을 돌려준다.

        FOR UPDATE는 role_permission_sets INSERT가 부모 row에 잡는 KEY SHARE와 충돌하므로,
        사용 중인 역할 수를 세기 전에 잠그면 새 역할 연결이 FK 오류가 아니라 409로 걸린다.
        """
        item = self.session.execute(
            self._permission_set_query()
            .where(DbPermissionSet.id == permission_set_id)
            .with_for_update(of=DbPermissionSet)
        ).scalar_one_or_none()
        return self._permission_set_summary(item) if item else None

    def lock_permission_sets(self, permission_set_ids) -> List[int]:
        """참조하려는 권한 세트를 KEY SHARE로 잠그고 실제 존재하는 id를 돌려준다.

        역할이 권한 세트를 연결하는 동안 그 세트가 삭제되지 않도록 막는다. 교착을 피하려고
        항상 id 오름차순으로 잠근다.
        """
        ids = sorted(set(permission_set_ids or []))
        if not ids:
            return []
        return list(
            self.session.execute(
                select(DbPermissionSet.id)
                .where(DbPermissionSet.id.in_(ids))
                .order_by(DbPermissionSet.id)
                .with_for_update(key_share=True)
            ).scalars()
        )

    def count_roles_using_permission_set(self, permission_set_id: int) -> int:
        return self.session.execute(
            select(func.count()).select_from(role_permission_sets).where(
                role_permission_sets.c.permission_set_id == permission_set_id
            )
        ).scalar_one()

    def held_role_ids(self, user_id: int):
        return dict(
            self.session.execute(
                select(user_roles.c.role_id, user_roles.c.source).where(user_roles.c.user_id == user_id)
            ).all()
        )

    def grant_roles(self, *, user_ids, role_id, source, granted_by_id, commit=True):
        user_ids = sorted(set(user_ids))
        locked_users = {
            user.id: user
            for user in self.session.execute(
                select(DbUser)
                .where(DbUser.id.in_(user_ids))
                .order_by(DbUser.id)
                .with_for_update(key_share=True)
                .execution_options(populate_existing=True)
            ).scalars()
        }
        outcomes = []
        for user_id in user_ids:
            user = locked_users.get(user_id)
            if user is None:
                outcomes.append(RoleGrantOutcome(user_id, "NOT_FOUND"))
            elif user.member_status not in ROLE_ELIGIBLE_MEMBER_STATUSES:
                outcomes.append(RoleGrantOutcome(user_id, "SKIPPED_INACTIVE"))
            elif role_id in self.held_role_ids(user_id):
                outcomes.append(RoleGrantOutcome(user_id, "SKIPPED_ALREADY_HELD"))
            else:
                self.session.execute(
                    insert(user_roles).values(
                        user_id=user_id,
                        role_id=role_id,
                        source=source,
                        granted_by_id=granted_by_id,
                    )
                )
                outcomes.append(RoleGrantOutcome(user_id, "GRANTED"))
        self._finish(None, commit)
        return outcomes

    def revoke_roles(self, *, user_ids, role_id, commit=True):
        user_ids = sorted(set(user_ids))
        self.session.execute(
            select(DbUser.id).where(DbUser.id.in_(user_ids)).order_by(DbUser.id).with_for_update(key_share=True)
        ).all()
        outcomes = []
        for user_id in user_ids:
            if role_id not in self.held_role_ids(user_id):
                outcome = "NOT_FOUND" if self.session.get(DbUser, user_id) is None else "SKIPPED_NOT_HELD"
                outcomes.append(RoleGrantOutcome(user_id, outcome))
            else:
                self.session.execute(
                    delete(user_roles).where(user_roles.c.user_id == user_id, user_roles.c.role_id == role_id)
                )
                outcomes.append(RoleGrantOutcome(user_id, "REVOKED"))
        self._finish(None, commit)
        return outcomes

    def add_role_exclusions(self, *, user_ids, role_id, excluded_by_id, commit=True):
        user_ids = sorted(set(user_ids))
        existing = set(
            self.session.execute(
                select(UserRoleExclusion.user_id).where(
                    UserRoleExclusion.user_id.in_(user_ids),
                    UserRoleExclusion.role_id == role_id,
                )
            ).scalars()
        )
        self.session.add_all(
            UserRoleExclusion(
                user_id=user_id,
                role_id=role_id,
                excluded_by_id=excluded_by_id,
            )
            for user_id in user_ids
            if user_id not in existing and self.session.get(DbUser, user_id) is not None
        )
        self._finish(None, commit)

    def remove_role_exclusions(self, *, user_ids, role_id, commit=True):
        user_ids = sorted(set(user_ids))
        self.session.execute(
            delete(UserRoleExclusion).where(
                UserRoleExclusion.user_id.in_(user_ids),
                UserRoleExclusion.role_id == role_id,
            )
        )
        self._finish(None, commit)

    def list_permission_change_history(self, *, target_user_id=None, role_id=None, page=1, limit=20):
        filters = []
        if target_user_id is not None:
            filters.append(DbPermissionChangeHistory.target_user_id == target_user_id)
        if role_id is not None:
            filters.append(DbPermissionChangeHistory.role_id == role_id)
        total = self.session.execute(
            select(func.count(DbPermissionChangeHistory.id)).where(*filters)
        ).scalar_one()
        rows = self.session.execute(
            select(DbPermissionChangeHistory)
            .where(*filters)
            .order_by(DbPermissionChangeHistory.created_at.desc(), DbPermissionChangeHistory.id.desc())
            .offset((page - 1) * limit)
            .limit(limit)
        ).scalars()
        items = [
            PermissionChangeHistoryItem(
                **{field: getattr(row, field) for field in PermissionChangeHistoryItem.__dataclass_fields__}
            )
            for row in rows
        ]
        return _paginated(items, total, page, limit)

    def list_permission_catalog_entries(self) -> List[PermissionCatalogItem]:
        permissions = self.session.execute(select(DbPermission).order_by(DbPermission.name)).scalars()
        return [
            PermissionCatalogItem(
                id=permission.id,
                name=permission.name,
                description=permission.description,
                area=permission.area,
            )
            for permission in permissions
        ]

    def _finish(self, instance, commit: bool) -> None:
        # Repositories participate in the caller's unit of work.  A mutation
        # is visible to subsequent reads after flush, while the route or
        # orchestrator owns the final commit/rollback boundary.
        self.session.flush()
        if instance is not None:
            self.session.refresh(instance)
