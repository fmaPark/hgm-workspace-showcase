from copy import deepcopy
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from core.persistence.meeting_repo import PostgresMeetingRepository
from core.persistence.models import Base, Department, DepartmentType
from core.schemas import Artifacts, MeetingFailureCode, MeetingInfo, MeetingStatus, ParticipantInfo
from core.services import meeting_state


def make_meeting():
    return MeetingInfo(
        department_id=1, author_id=101, author_nick="참석자", guild_id=123,
        status=MeetingStatus.FAILED,
        failure_code=MeetingFailureCode.DRIVE_UPLOAD_FAILED,
        failure_message="previous failure",
        failed_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        participants={101: ParticipantInfo("101", 1.0)},
        artifacts=Artifacts(audio_path="recording.wav", share_url="https://example.test/audio"),
    )


@pytest.mark.parametrize("status", [
    MeetingStatus.RECORDING, MeetingStatus.PROCESSING, MeetingStatus.STOPPED,
    MeetingStatus.TRANSCRIBED, MeetingStatus.SUMMARIZED, MeetingStatus.UPLOADED,
])
def test_nonfailure_state_clears_all_previous_failure_details_without_changing_meeting_data(status):
    meeting = make_meeting()
    original = deepcopy(vars(meeting))

    meeting_state.set_meeting_status(meeting, status)

    original.update(status=status, failure_code=None, failure_message=None, failed_at=None)
    assert vars(meeting) == original


def test_setting_failed_status_preserves_existing_details_without_recording_a_new_failure():
    meeting = make_meeting()
    original = deepcopy(vars(meeting))
    meeting.status = MeetingStatus.PROCESSING

    meeting_state.set_meeting_status(meeting, MeetingStatus.FAILED)

    assert vars(meeting) == original


def test_processing_is_saved_once_after_all_failure_details_are_cleared():
    meeting = make_meeting()
    snapshots = []
    repository = Mock()
    repository.update.side_effect = lambda value: snapshots.append(deepcopy(value))

    meeting_state.mark_meeting_processing(meeting, repository)

    repository.update.assert_called_once_with(meeting)
    assert snapshots[0].status == MeetingStatus.PROCESSING
    assert snapshots[0].failure_code is None
    assert snapshots[0].failure_message is None
    assert snapshots[0].failed_at is None


def test_failed_records_new_utc_time_and_preserves_unrelated_data_before_saving(monkeypatch):
    meeting = make_meeting()
    original = deepcopy(vars(meeting))
    now = datetime(2026, 10, 11, 12, 30, tzinfo=timezone.utc)
    clock = Mock()
    clock.now.return_value = now
    monkeypatch.setattr(meeting_state, "datetime", clock)
    snapshots = []
    repository = Mock()
    repository.update.side_effect = lambda value: snapshots.append(deepcopy(value))

    meeting_state.mark_meeting_failed(meeting, "STT_FAILED", ValueError("  failed\n"), repository)

    original.update(status=MeetingStatus.FAILED, failure_code=MeetingFailureCode.STT_FAILED,
                    failure_message="  failed\n", failed_at=now)
    assert vars(meeting) == original
    assert vars(snapshots[0]) == original
    repository.update.assert_called_once_with(meeting)
    clock.now.assert_called_once_with(timezone.utc)


@pytest.mark.parametrize("message", ["", "  leading and trailing  ", "line 1\nline 2", "한" * 499, "한" * 500, "한" * 501])
def test_failure_message_keeps_whitespace_and_truncates_at_500_characters(message):
    meeting = make_meeting()

    meeting_state.mark_meeting_failed(meeting, MeetingFailureCode.MANUAL_SUMMARY_FAILED, RuntimeError(message))

    assert meeting.failure_message == message[:500]
    assert meeting.failure_code == MeetingFailureCode.MANUAL_SUMMARY_FAILED
    assert meeting.failed_at.tzinfo == timezone.utc


@pytest.mark.parametrize("custom_code,expected", [
    ("ASANA_SECTION_ADD_FAILED", MeetingFailureCode.ASANA_SECTION_ADD_FAILED),
    (MeetingFailureCode.PLANE_WORK_ITEM_CREATE_FAILED, MeetingFailureCode.PLANE_WORK_ITEM_CREATE_FAILED),
    ("NOT_A_CODE", MeetingFailureCode.UNKNOWN_FAILED),
    (None, MeetingFailureCode.UNKNOWN_FAILED),
])
def test_exception_failure_code_overrides_default_even_when_invalid(custom_code, expected):
    error = RuntimeError("failed")
    error.failure_code = custom_code
    assert meeting_state.failure_code_from_exception(MeetingFailureCode.STT_FAILED, error) == expected


def test_exception_without_failure_code_uses_default():
    assert meeting_state.failure_code_from_exception(
        MeetingFailureCode.STT_FAILED, RuntimeError("failed"),
    ) == MeetingFailureCode.STT_FAILED


@pytest.mark.parametrize("action", ["processing", "failed"])
def test_persistence_failure_propagates_after_in_memory_state_changes(action):
    meeting = make_meeting()
    repository = Mock()
    error = RuntimeError("database unavailable")
    repository.update.side_effect = error

    with pytest.raises(RuntimeError) as raised:
        if action == "processing":
            meeting_state.mark_meeting_processing(meeting, repository)
        else:
            meeting_state.mark_meeting_failed(meeting, "INVALID", "current failure", repository)

    assert raised.value is error
    repository.update.assert_called_once_with(meeting)
    if action == "processing":
        assert meeting.status == MeetingStatus.PROCESSING
        assert (meeting.failure_code, meeting.failure_message, meeting.failed_at) == (None, None, None)
    else:
        assert meeting.status == MeetingStatus.FAILED
        assert meeting.failure_code == MeetingFailureCode.UNKNOWN_FAILED
        assert meeting.failure_message == "current failure"


def test_failure_then_retry_state_round_trips_through_repository():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            db.add(Department(id=1, name="개발팀", type=DepartmentType.TEAM))
            db.commit()
            repository = PostgresMeetingRepository(db)
            meeting = make_meeting()
            repository.add(meeting)

            meeting_state.mark_meeting_failed(meeting, "STT_EMPTY_RESULT", "empty text", repository)
            db.expire_all()
            failed = repository.get(meeting.id)
            assert failed.status == MeetingStatus.FAILED
            assert failed.failure_code == MeetingFailureCode.STT_EMPTY_RESULT
            assert failed.failure_message == "empty text"
            assert failed.failed_at is not None

            meeting_state.mark_meeting_processing(failed, repository)
            db.expire_all()
            processing = repository.get(meeting.id)
            assert processing.status == MeetingStatus.PROCESSING
            assert (processing.failure_code, processing.failure_message, processing.failed_at) == (None, None, None)
            assert processing.artifacts == meeting.artifacts
            assert processing.participants == meeting.participants
    finally:
        engine.dispose()
