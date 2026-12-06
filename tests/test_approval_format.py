import asyncio
import logging
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from core.persistence.approval_repo import PostgresApprovalRepository
from core.persistence.models import Base, Department, DepartmentType, Position, User
from core.persistence.user_repo import PostgresUserRepository
from core.persistence.department_repo import PostgresDepartmentRepository
from core.services.approval_service import ApprovalService
from core.services.approval_format_service import ApprovalFormatService
from core.services import ApprovalServiceError
from core.persistence.models import (
    ApprovalCategory as DbApprovalCategory,
    ApprovalFormTemplate as DbApprovalFormTemplate
)

from api.schemas.approval import ApprovalFormTemplate, ApprovalFormTemplateCreate, ApprovalFormTemplateUpdate
from api.routes.approval_format import create_form, update_form


@pytest.fixture()
def approval_context():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()

    drafter = User(username="drafter", is_active=True, discord_id="1001")
    approver = User(username="approver", is_active=True, discord_id="1002")
    second_approver = User(username="second", is_active=True, discord_id="1003")
    session.add_all([drafter, approver, second_approver])
    session.flush()

    department = Department(name="Ops", type=DepartmentType.TEAM)
    position = Position(name="Lead", level=1, is_manager=True)

    session.add_all([department, position])
    session.flush()

    approval_repo = PostgresApprovalRepository(session)
    user_repo = PostgresUserRepository(session)
    department_repo = PostgresDepartmentRepository(session)
    category = approval_repo.create_category(code="OPS", name="운영", department_id=department.id)
    line = approval_repo.create_line_template(
        name="기본",
        department_id=department.id,
        steps=[
            {"step_order": 1, "approver_position_id": position.id},
            {"step_order": 2, "approver_department_id": department.id, "approver_position_id": position.id},
            {"step_order": 3, "approver_user_id": drafter.id}
        ]
    )
    form = approval_repo.create_form_template(
        code="BASIC",
        name="기본기안",
        fields={"body": {"required": True}},
        category_id=category.id,
        default_line_template_id=line.id,
        manager_id=drafter.id,
        department_id=department.id,
    )
    service = ApprovalService(approval_repo, user_repo, department_repo)

    return {
        "session": session,
        "repo": approval_repo,
        "service": service,
        "form": form,
        "drafter": drafter,
        "approver": approver,
        "second_approver": second_approver,
    }


@pytest.mark.parametrize("line_field", [{}, {"default_line_template_id": None}])
def test_form_creation_allows_no_default_line(approval_context, line_field):
    ctx = approval_context
    payload = ApprovalFormTemplateCreate(
        code="MANUAL", name="직접 지정 양식", category_id=ctx["form"].category_id,
        manager_id=ctx["drafter"].id,
        fields={"schema": {"type": "object", "properties": {"body": {"type": "string"}}}},
        **line_field,
    )
    created = asyncio.run(create_form(payload, ctx["repo"], ctx["drafter"]))
    assert ApprovalFormTemplate.model_validate(created).default_line_template_id is None
    assert ctx["repo"].get_form_template(created.id).default_line_template_id is None
    assert ctx["service"].get_form_template_with_line(created.id)["line_template"] is None


def test_form_update_distinguishes_omitted_line_from_explicit_clear(approval_context):
    ctx = approval_context
    original_line = ctx["form"].default_line_template_id
    renamed = asyncio.run(update_form(
        ctx["form"].id, ApprovalFormTemplateUpdate(name="이름 변경"), ctx["repo"], ctx["drafter"],
    ))
    assert renamed.default_line_template_id == original_line
    cleared = asyncio.run(update_form(
        ctx["form"].id, ApprovalFormTemplateUpdate(default_line_template_id=None), ctx["repo"], ctx["drafter"],
    ))
    assert cleared.default_line_template_id is None
    assert ctx["repo"].get_form_template(cleared.id).default_line_template_id is None
    restored = asyncio.run(update_form(
        ctx["form"].id, ApprovalFormTemplateUpdate(default_line_template_id=original_line), ctx["repo"], ctx["drafter"],
    ))
    assert restored.default_line_template_id == original_line


def test_delete_category_success_and_logging(approval_context, caplog):
    session = approval_context["session"]
    base_service = approval_context["service"]
    drafter = approval_context["drafter"]

    format_service = ApprovalFormatService(
        approval_repo=base_service.approval_repo,
        user_repo=base_service.user_repo,
        approval_service=base_service
    )

    test_category = DbApprovalCategory(
        code="TEMP_CAT",
        name="삭제 대상 카테고리",
        description="테스트 후 영구 삭제될 카테고리입니다.",
        is_global=False,
        is_active=True,
        order_index=1,
        created_by_id=drafter.id
    )
    session.add(test_category)
    session.commit()

    category_id = test_category.id
    actor_user_id = drafter.id

    with caplog.at_level(logging.INFO):
        result = format_service.delete_category(category_id=category_id, user_id=actor_user_id)

    assert result is True

    deleted_category = format_service.approval_repo.get_category(category_id)
    assert deleted_category is None

    assert "[AUDIT_LOG]" in caplog.text
    assert "DELETE_CATEGORY" in caplog.text
    assert f'"actor_user_id": {actor_user_id}' in caplog.text
    assert f'"target_category_id": {category_id}' in caplog.text
    assert '"code": "TEMP_CAT"' in caplog.text
    assert '"name": "삭제 대상 카테고리"' in caplog.text


def test_delete_category_fails_when_has_child_forms(approval_context):
    session = approval_context["session"]
    base_service = approval_context["service"]
    drafter = approval_context["drafter"]
    form = approval_context["form"]

    format_service = ApprovalFormatService(
        approval_repo=base_service.approval_repo,
        user_repo=base_service.user_repo,
        approval_service=base_service
    )

    protected_category = DbApprovalCategory(
        code="PROTECTED_CAT",
        name="양식이 있는 카테고리",
        is_active=True,
        created_by_id=drafter.id
    )
    session.add(protected_category)
    session.commit()

    child_form = DbApprovalFormTemplate(
        category_id=protected_category.id,
        code="CHILD_FORM_01",
        name="하위 기안 양식",
        description="카테고리 삭제를 막기 위한 양식",
        is_active=True,
        default_line_template_id=form.default_line_template_id,
        manager_id=form.manager_id if hasattr(form, 'manager_id') else drafter.id,
        created_by_id=drafter.id,
        fields=[]
    )
    session.add(child_form)
    session.commit()

    with pytest.raises(ApprovalServiceError) as exc_info:
        format_service.delete_category(category_id=protected_category.id, user_id=drafter.id)

    assert "해당 카테고리에 연결된 기안 양식이 존재하여 삭제할 수 없습니다." in str(exc_info.value)

    remaining_category = format_service.approval_repo.get_category(protected_category.id)
    assert remaining_category is not None
    assert remaining_category.code == "PROTECTED_CAT"


def test_line_template_viewers_round_trip_on_create_and_update(approval_context):
    repo = approval_context["repo"]
    drafter = approval_context["drafter"]
    approver = approval_context["approver"]
    second_approver = approval_context["second_approver"]

    line = repo.create_line_template(
        name="viewer-line",
        created_by_id=drafter.id,
        steps=[{"step_order": 1, "approver_user_id": approver.id}],
        viewer_ids=[second_approver.id, second_approver.id],
    )

    assert line.viewer_ids == [second_approver.id]
    assert repo.get_line_template(line.id).viewer_ids == [second_approver.id]

    updated = repo.update_line_template(
        line.id,
        viewer_ids=[drafter.id],
    )

    assert updated.viewer_ids == [drafter.id]
    listed = next(
        item
        for item in repo.list_line_templates(include_inactive=True)
        if item.id == line.id
    )
    assert listed.viewer_ids == [drafter.id]


def test_line_template_create_rejects_invalid_or_approver_viewer(approval_context):
    base_service = approval_context["service"]
    format_service = ApprovalFormatService(
        approval_repo=base_service.approval_repo,
        user_repo=base_service.user_repo,
        approval_service=base_service,
    )
    approver = approval_context["approver"]

    payload = {
        "name": "validated-viewers",
        "steps": [{"step_order": 1, "approver_user_id": approver.id}],
    }
    with pytest.raises(ApprovalServiceError, match="공람자 사용자를 찾을 수 없습니다"):
        format_service.create_line_template(
            approval_context["drafter"].id,
            {**payload, "viewer_ids": [999999]},
        )

    with pytest.raises(ApprovalServiceError, match="결재자와 공람자로 중복"):
        format_service.create_line_template(
            approval_context["drafter"].id,
            {**payload, "viewer_ids": [approver.id]},
        )


def test_line_template_update_is_atomic_and_validated(approval_context):
    base_service = approval_context["service"]
    format_service = ApprovalFormatService(
        approval_repo=base_service.approval_repo,
        user_repo=base_service.user_repo,
        approval_service=base_service,
    )
    repo = approval_context["repo"]
    approver = approval_context["approver"]
    second_approver = approval_context["second_approver"]
    drafter = approval_context["drafter"]
    line = repo.create_line_template(
        name="before-update",
        steps=[{"step_order": 1, "approver_user_id": approver.id}],
        viewer_ids=[drafter.id],
    )

    with pytest.raises(ApprovalServiceError, match="중복 포함"):
        format_service.update_line_template(
            line.id,
            {
                "name": "must-not-persist",
                "viewer_ids": [second_approver.id],
                "steps": [
                    {"step_order": 1, "approver_user_id": approver.id},
                    {"step_order": 2, "approver_user_id": approver.id},
                ],
            },
        )

    unchanged = repo.get_line_template(line.id)
    assert unchanged.name == "before-update"
    assert unchanged.viewer_ids == [drafter.id]
    assert [step.approver_user_id for step in unchanged.steps] == [approver.id]

    null_preserved = format_service.update_line_template(
        line.id,
        {"viewer_ids": None},
    )
    assert null_preserved.viewer_ids == [drafter.id]

    updated = format_service.update_line_template(
        line.id,
        {
            "name": "after-update",
            "viewer_ids": [drafter.id],
            "steps": [
                {"step_order": 1, "approver_user_id": second_approver.id},
            ],
        },
    )
    assert updated.name == "after-update"
    assert updated.viewer_ids == [drafter.id]
    assert [step.approver_user_id for step in updated.steps] == [second_approver.id]
