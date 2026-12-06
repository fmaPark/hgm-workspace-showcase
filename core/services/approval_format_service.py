import logging
import json
from typing import List, Optional, Dict, Any
from dataclasses import asdict

from core.repositories import ApprovalRepository, UserRepository
from core.services import ApprovalServiceError, ApprovalService
import bot_instance


logger = logging.getLogger(__name__)


class ApprovalFormatService:
    def __init__(
        self,
        approval_repo: ApprovalRepository,
        user_repo: UserRepository,
        approval_service: ApprovalService
    ):
        self.approval_repo = approval_repo
        self.user_repo = user_repo
        self.approval_service = approval_service

    def create_category(self, user_id: int, payload: Dict[str, Any]):
        return self.approval_repo.create_category(
            code=payload["code"],
            name=payload["name"],
            description=payload.get("description"),
            department_id=payload.get("department_id"),
            is_global=payload.get("is_global", False),
            is_active=payload.get("is_active", True),
            order_index=payload.get("order_index", 0),
            created_by_id=user_id
        )

    def list_categories_with_stats(self, department_id: Optional[int] = None) -> List[Dict[str, Any]]:
        categories = self.approval_repo.list_categories(department_id=department_id, include_inactive=True)
        if not categories:
            return []

        category_ids = [cat.id for cat in categories]
        form_counts = self.approval_repo.count_forms_by_categories(category_ids)

        result = []
        for cat in categories:
            cat_dict = asdict(cat)
            cat_dict["form_count"] = form_counts.get(cat.id, 0)
            result.append(cat_dict)
        return result

    def delete_category(self, category_id: int, user_id: int):
        form_counts = self.approval_repo.count_forms_by_categories([category_id])
        if form_counts.get(category_id, 0) > 0:
            raise ApprovalServiceError("해당 카테고리에 연결된 기안 양식이 존재하여 삭제할 수 없습니다.")

        target_category = self.approval_repo.get_category(category_id)
        if not target_category:
            raise ApprovalServiceError("Category not found", 404)

        deleted = self.approval_repo.delete_category(category_id)
        if not deleted:
            raise ApprovalServiceError("Failed to delete category", 500)

        try:
            category_dict = asdict(target_category)
            if category_dict.get('created_at'):
                category_dict['created_at'] = category_dict['created_at'].isoformat()
            if category_dict.get('updated_at'):
                category_dict['updated_at'] = category_dict['updated_at'].isoformat()

            log_payload = {
                "action": "DELETE_CATEGORY",
                "actor_user_id": user_id,
                "target_category_id": category_id,
                "deleted_data": category_dict
            }
            # 별도 로그 수집기에서 파싱하기 쉽도록 JSON 형태로 이력 보존
            logger.info(f"[AUDIT_LOG] {json.dumps(log_payload, ensure_ascii=False)}")

        except Exception as e:
            # 로그 작성 실패가 삭제 트랜잭션 정상 응답을 방해하지 않도록 처리
            logger.error(f"카테고리 삭제 이력 로깅 실패: {e}")

        return True

    def list_forms_with_stats(self, category_id: Optional[int] = None, department_id: Optional[int] = None) -> List[Dict[str, Any]]:
        forms = self.approval_repo.list_form_templates(category_id=category_id, department_id=department_id, include_inactive=True)
        if not forms:
            return []

        # [DB 최적화] 진행 중인 문서 존재 여부를 한 번의 EXISTS 쿼리로 매핑
        form_ids = [form.id for form in forms]
        active_status_map = self.approval_repo.check_active_requests_for_forms(form_ids)

        result = []
        for form in forms:
            form_dict = asdict(form)
            form_dict["has_active_approval"] = active_status_map.get(form.id, False)
            result.append(form_dict)
        return result

    def delete_form(self, form_id: int):
        # [DB 최적화] 진행 중인 결재 문서 확인 (단건 조회)
        active_status_map = self.approval_repo.check_active_requests_for_forms([form_id])
        if active_status_map.get(form_id, False):
            raise ApprovalServiceError("현재 진행 중인 결재 문서가 있어 양식을 비활성화할 수 없습니다.")

        updated = self.approval_repo.update_form_template(form_id, is_active=False)
        if not updated:
            raise ApprovalServiceError("Form template not found", 404)
        return updated

    async def update_form_manager(self, form_id: int, new_manager_id: int):
        form = self.approval_repo.get_form_template(form_id)
        if not form:
            raise ApprovalServiceError("Form template not found", 404)

        old_manager_id = form.manager_id
        if old_manager_id == new_manager_id:
            return form

        updated_form = self.approval_repo.update_form_template(form_id, manager_id=new_manager_id)

        # [우회] DB 구조 제약에 따라 시스템 알림은 디스코드로 다이렉트 전송
        try:
            if bot_instance.bot_manager and bot_instance.bot_manager.bot:
                old_user = self.user_repo.get_user_by_id(old_manager_id)
                new_user = self.user_repo.get_user_by_id(new_manager_id)

                if old_user and old_user.discord_id:
                    discord_user = await bot_instance.bot_manager.bot.fetch_user(int(old_user.discord_id))
                    await discord_user.send(f"[{form.name}] 기안 양식의 관리 담당자에서 해제되었습니다.")

                if new_user and new_user.discord_id:
                    discord_user = await bot_instance.bot_manager.bot.fetch_user(int(new_user.discord_id))
                    await discord_user.send(f"[{form.name}] 기안 양식의 신규 관리 담당자로 지정되었습니다.")
        except Exception as e:
            # 디스코드 전송 실패가 비즈니스 로직(양식 업데이트) 실패로 이어지지 않도록 예외 처리
            print(f"디스코드 매니저 변경 알림 전송 실패: {e}")

        return updated_form

    # ==========================================
    # 3. Line Template 관리 로직
    # ==========================================
    def _validate_line_steps(self, steps: List[Dict[str, Any]]) -> List[int]:
        if not steps:
            raise ApprovalServiceError("결재선에는 최소 1명 이상의 결재자가 포함되어야 합니다.")

        approver_user_ids = []
        for step in steps:
            user = step.get("approver_user_id")
            dept = step.get("approver_department_id")
            pos = step.get("approver_position_id")

            if not any([user, dept, pos]):
                raise ApprovalServiceError("각 결재 단계에는 특정 사용자, 부서, 또는 직책 중 하나 이상이 지정되어야 합니다.")

            if user:
                approver_user_ids.append(user)

        if len(approver_user_ids) != len(set(approver_user_ids)):
            raise ApprovalServiceError("결재선 내에 동일한 결재자가 중복 포함될 수 없습니다.")

        return approver_user_ids

    def _validate_line_viewers(
        self,
        viewer_ids: List[int],
        approver_user_ids: List[int],
    ) -> List[int]:
        normalized_viewer_ids = list(dict.fromkeys(viewer_ids))
        for viewer_id in normalized_viewer_ids:
            if not self.user_repo.get_user_by_id(viewer_id):
                raise ApprovalServiceError(f"공람자 사용자를 찾을 수 없습니다: {viewer_id}")
        if set(normalized_viewer_ids).intersection(approver_user_ids):
            raise ApprovalServiceError("동일한 사용자를 결재자와 공람자로 중복 지정할 수 없습니다.")
        return normalized_viewer_ids

    def create_line_template(self, user_id: int, payload: Dict[str, Any]):
        steps = payload.get("steps", [])
        approver_user_ids = self._validate_line_steps(steps)
        viewer_ids = self._validate_line_viewers(
            payload.get("viewer_ids", []),
            approver_user_ids,
        )

        return self.approval_repo.create_line_template(
            name=payload["name"],
            description=payload.get("description"),
            department_id=payload.get("department_id"),
            is_global=payload.get("is_global", False),
            is_active=payload.get("is_active", True),
            created_by_id=user_id,
            steps=steps,
            viewer_ids=viewer_ids,
        )

    def list_lines_with_stats(self, department_id: Optional[int] = None) -> List[Dict[str, Any]]:
        lines = self.approval_repo.list_line_templates(department_id=department_id, include_inactive=True)
        if not lines:
            return []

        # [DB 최적화] 결재선 ID 리스트만 뽑아서 몇 개의 폼에서 사용하는지 1번 쿼리로 집계
        line_ids = [line.id for line in lines]
        used_counts = self.approval_repo.count_used_forms_by_line_templates(line_ids)

        result = []
        for line in lines:
            line_dict = asdict(line)
            line_dict["used_form_count"] = used_counts.get(line.id, 0)
            result.append(line_dict)
        return result

    def update_line_template(self, template_id: int, payload: Dict[str, Any]):
        current = self.approval_repo.get_line_template(template_id)
        if not current:
            raise ApprovalServiceError("Approval line not found", 404)

        steps = payload.get("steps")
        approver_user_ids = (
            self._validate_line_steps(steps)
            if steps is not None
            else [
                step.approver_user_id
                for step in current.steps
                if step.approver_user_id is not None
            ]
        )
        requested_viewer_ids = payload.get("viewer_ids")
        viewer_ids = self._validate_line_viewers(
            current.viewer_ids if requested_viewer_ids is None else requested_viewer_ids,
            approver_user_ids,
        )
        update_payload = dict(payload)
        if requested_viewer_ids is not None:
            update_payload["viewer_ids"] = viewer_ids
        else:
            update_payload.pop("viewer_ids", None)
        return self.approval_repo.update_line_template(
            template_id=template_id,
            **update_payload,
        )

    def update_line_steps(self, template_id: int, steps: List[Dict[str, Any]]):
        current = self.approval_repo.get_line_template(template_id)
        if not current:
            return None
        approver_user_ids = self._validate_line_steps(steps)
        self._validate_line_viewers(current.viewer_ids, approver_user_ids)
        return self.approval_repo.replace_line_template_steps(
            template_id=template_id,
            steps=steps,
        )

    def delete_line_template(self, line_id: int):
        # [DB 최적화] 단건 결재선 사용 폼 개수 쿼리
        used_counts = self.approval_repo.count_used_forms_by_line_templates([line_id])
        if used_counts.get(line_id, 0) > 0:
            raise ApprovalServiceError("해당 결재선을 기본 결재선으로 사용하는 기안 양식이 존재하여 삭제할 수 없습니다.")

        updated = self.approval_repo.update_line_template(line_id, is_active=False)
        if not updated:
            raise ApprovalServiceError("Approval line not found", 404)
        return updated
