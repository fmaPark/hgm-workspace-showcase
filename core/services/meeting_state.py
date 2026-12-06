"""Meeting state updates shared by manual and post-recording processing.

Callers own transition timing, failure-code selection, artifacts and sessions.
These helpers retain the existing retry behavior without restricting source states.
"""

from datetime import datetime, timezone

from core.schemas import MeetingFailureCode, MeetingInfo, MeetingStatus

MAX_FAILURE_MESSAGE_LENGTH = 500


def _normalize_failure_code(code: MeetingFailureCode | str) -> MeetingFailureCode:
    if isinstance(code, MeetingFailureCode):
        return code
    try:
        return MeetingFailureCode(code)
    except ValueError:
        return MeetingFailureCode.UNKNOWN_FAILED


def set_meeting_status(meeting_info: MeetingInfo, status: MeetingStatus) -> None:
    """Change state in memory; non-failure states clear previous failure details."""
    meeting_info.status = status
    if status != MeetingStatus.FAILED:
        meeting_info.failure_code = None
        meeting_info.failure_message = None
        meeting_info.failed_at = None


def mark_meeting_processing(meeting_info: MeetingInfo, meeting_repository=None) -> None:
    set_meeting_status(meeting_info, MeetingStatus.PROCESSING)
    if meeting_repository is not None:
        meeting_repository.update(meeting_info)


def mark_meeting_failed(
    meeting_info: MeetingInfo,
    code: MeetingFailureCode | str,
    error: Exception | str,
    meeting_repository=None,
) -> None:
    set_meeting_status(meeting_info, MeetingStatus.FAILED)
    meeting_info.failure_code = _normalize_failure_code(code)
    meeting_info.failure_message = str(error)[:MAX_FAILURE_MESSAGE_LENGTH]
    meeting_info.failed_at = datetime.now(timezone.utc)
    if meeting_repository is not None:
        meeting_repository.update(meeting_info)


def failure_code_from_exception(default_code: MeetingFailureCode, error: Exception) -> MeetingFailureCode:
    return _normalize_failure_code(getattr(error, "failure_code", default_code.value))
