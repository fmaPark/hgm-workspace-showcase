"""인증과 접근 정책의 기존 공개 호출 경로.

라우트와 dependency_overrides가 같은 함수 객체를 사용하도록 구현을 재노출한다.
기능별 정책은 access_policies에서, 토큰·사용자 인증은 authentication에서 관리한다.
"""

from api.authentication import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    ACCESS_TOKEN_TYPE,
    ALGORITHM,
    REFRESH_TOKEN_EXPIRE_MINUTES,
    REFRESH_TOKEN_TYPE,
    REGISTRATION_TICKET_EXPIRE_MINUTES,
    REGISTRATION_TOKEN_TYPE,
    SECRET_KEY,
    RegistrationTicket,
    _credentials_exception as _credentials_exception,
    _get_user_from_token as _get_user_from_token,
    bearer_scheme,
    create_access_token,
    create_refresh_token,
    create_registration_ticket,
    create_token,
    decode_token,
    get_current_active_user,
    get_current_user,
    get_current_user_from_refresh_token,
    require_registration_ticket,
)
from api.access_policies.common import has_permission
from api.access_policies.meeting import (
    _has_meeting_department_access as _has_meeting_department_access,
    get_meeting_access,
    get_meeting_read_access,
)
from api.access_policies.organization import (
    assert_can_write_scope,
    assert_scope_payload_valid,
    resolve_headquarters_ids,
)
from api.access_policies.learning import (
    assert_can_edit_learning_object,
    resolve_learning_targets,
    resolve_visible_author_ids,
)

__all__ = [
    "ACCESS_TOKEN_EXPIRE_MINUTES",
    "ACCESS_TOKEN_TYPE",
    "ALGORITHM",
    "REFRESH_TOKEN_EXPIRE_MINUTES",
    "REFRESH_TOKEN_TYPE",
    "REGISTRATION_TICKET_EXPIRE_MINUTES",
    "REGISTRATION_TOKEN_TYPE",
    "SECRET_KEY",
    "RegistrationTicket",
    "bearer_scheme",
    "create_access_token",
    "create_refresh_token",
    "create_registration_ticket",
    "create_token",
    "decode_token",
    "get_current_active_user",
    "get_current_user",
    "get_current_user_from_refresh_token",
    "require_registration_ticket",
    "has_permission",
    "get_meeting_access",
    "get_meeting_read_access",
    "assert_can_write_scope",
    "assert_scope_payload_valid",
    "resolve_headquarters_ids",
    "assert_can_edit_learning_object",
    "resolve_learning_targets",
    "resolve_visible_author_ids",
]
