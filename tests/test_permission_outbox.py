from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from core.persistence.models import Base, PermissionSyncJob, Role, User
from core.services.permission_outbox import enqueue_permission_sync_outbox


def test_permission_outbox_deduplicates_pending_jobs_by_provider_and_user():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    user = User(username="member", is_active=True)
    session.add_all([user, Role(name="role")])
    session.flush()

    first = enqueue_permission_sync_outbox(session, [user.id, user.id], trigger_type="ROLE_GRANTED")
    second = enqueue_permission_sync_outbox(session, [user.id], trigger_type="ROLE_UPDATED")
    session.commit()

    assert len(first) == 2
    assert len(second) == 2
    assert session.query(PermissionSyncJob).count() == 2
    assert {job.trigger_type for job in session.query(PermissionSyncJob).all()} == {"ROLE_UPDATED"}
    session.close()


def test_permission_outbox_merges_withdrawal_identity_into_existing_pending_jobs():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    user = User(username="departing-member", is_active=True)
    session.add(user)
    session.flush()

    enqueue_permission_sync_outbox(session, [user.id], trigger_type="ROLE_GRANTED")
    enqueue_permission_sync_outbox(
        session,
        [user.id],
        trigger_type="USER_WITHDRAWN",
        payloads_by_provider={
            "GOOGLE_DRIVE": {"cleanup_identity": {"email": "drive@example.com"}},
            "PLANE": {"cleanup_identity": {"email": "plane@example.com"}},
        },
    )
    session.commit()

    jobs = session.query(PermissionSyncJob).filter_by(user_id=user.id).all()
    assert len(jobs) == 2
    assert {job.trigger_type for job in jobs} == {"USER_WITHDRAWN"}
    assert {job.provider: job.payload for job in jobs} == {
        "GOOGLE_DRIVE": {"cleanup_identity": {"email": "drive@example.com"}},
        "PLANE": {"cleanup_identity": {"email": "plane@example.com"}},
    }
    session.close()
