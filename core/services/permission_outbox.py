from typing import List, Mapping, Optional, Tuple

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from core.persistence.models import PermissionSyncJob, PermissionSyncJobStatus, PermissionSyncProvider

# uq_permission_sync_jobs_pending_provider_user의 조건과 같아야 ON CONFLICT가 그 부분 index를
# arbiter로 고른다.
_PENDING_PREDICATE = text(f"status = '{PermissionSyncJobStatus.PENDING.value}'")  # nosemgrep: python.sqlalchemy.security.audit.avoid-sqlalchemy-text.avoid-sqlalchemy-text

_INSERT_BY_DIALECT = {"postgresql": postgresql_insert, "sqlite": sqlite_insert}


def enqueue_permission_sync_outbox(
    db: Session,
    user_ids: List[int],
    *,
    trigger_type: str,
    providers: Tuple[PermissionSyncProvider, ...] = (
        PermissionSyncProvider.GOOGLE_DRIVE,
        PermissionSyncProvider.PLANE,
    ),
    payloads_by_provider: Optional[Mapping[str, Mapping[str, object]]] = None,
) -> List[PermissionSyncJob]:
    """Upsert one pending job per changed user/provider without committing.

    존재하지 않는 행에는 SELECT ... FOR UPDATE가 걸리지 않으므로 "조회 후 INSERT"로는 동시
    INSERT를 직렬화하지 못한다. 같은 사용자/provider를 건드리는 두 트랜잭션이 모두 pending
    job이 없다고 판단하면 한쪽이 부분 unique index의 IntegrityError로 실패하면서 같은
    트랜잭션의 역할 변경과 이력까지 되돌린다. 부분 index를 arbiter로 삼는 ON CONFLICT는
    경합하는 쪽을 기다렸다가 기존 pending job에 병합한다.
    """
    ids = sorted(set(user_ids))
    provider_values = list(dict.fromkeys(provider.value for provider in providers))
    if not ids or not provider_values:
        return []

    insert = _INSERT_BY_DIALECT[db.get_bind().dialect.name]
    statement = insert(PermissionSyncJob).values(
        [
            {
                "provider": provider,
                "status": PermissionSyncJobStatus.PENDING.value,
                "user_id": user_id,
                "trigger_type": trigger_type,
                "payload": dict((payloads_by_provider or {}).get(provider, {})),
            }
            for user_id in ids
            for provider in provider_values
        ]
    )
    db.execute(
        statement.on_conflict_do_update(
            index_elements=[PermissionSyncJob.provider, PermissionSyncJob.user_id],
            index_where=_PENDING_PREDICATE,
            set_={"trigger_type": statement.excluded.trigger_type},
        )
    )
    jobs = list(
        db.execute(
            select(PermissionSyncJob)
            .where(
                PermissionSyncJob.status == PermissionSyncJobStatus.PENDING.value,
                PermissionSyncJob.provider.in_(provider_values),
                PermissionSyncJob.user_id.in_(ids),
            )
            .order_by(PermissionSyncJob.user_id, PermissionSyncJob.provider)
            # core INSERT는 identity map을 갱신하지 않으므로 이미 적재된 인스턴스를 덮어쓴다.
            .execution_options(populate_existing=True)
        ).scalars()
    )
    for job in jobs:
        incoming_payload = dict(
            (payloads_by_provider or {}).get(job.provider, {})
        )
        if incoming_payload:
            job.payload = {**(job.payload or {}), **incoming_payload}
    db.flush()
    return jobs
