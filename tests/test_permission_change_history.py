from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.persistence.models import Base, PermissionChangeHistory, Role, User
from core.services.permission_change_history import record_permission_change
from core.persistence.rbac_repo import PostgresRbacRepository


def test_permission_change_history_records_snapshots_without_committing():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    actor = User(username="actor")
    target = User(username="target")
    role = Role(name="developer")
    session.add_all([actor, target, role])
    session.flush()

    record_permission_change(
        session,
        change_type="ROLE_GRANTED",
        target_user_id=target.id,
        changed_by_id=actor.id,
        role_id=role.id,
        role_name_snapshot=role.name,
        before_roles=[],
        after_roles=[role.name],
        added_permissions=["meeting:read"],
        removed_permissions=[],
        reason="역할 부여",
    )
    session.flush()

    history = session.query(PermissionChangeHistory).one()
    assert history.target_user_name_snapshot == "target"
    assert history.changed_by_name_snapshot == "actor"
    assert history.role_name_snapshot == "developer"
    assert history.added_permissions == ["meeting:read"]
    result = PostgresRbacRepository(session).list_permission_change_history(
        target_user_id=target.id, page=1, limit=20
    )
    assert result["total"] == 1
    assert result["items"][0].role_name_snapshot == "developer"
    assert PostgresRbacRepository(session).delete_role(role.id)
    session.refresh(history)
    assert history.role_id is None
    assert history.role_name_snapshot == "developer"
    session.close()
