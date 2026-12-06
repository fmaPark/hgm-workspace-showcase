"""Recording completion keeps its state, artifact checkpoints and retry behavior."""

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from bot_commands import processing
from core.schemas import Artifacts, Department, MeetingFailureCode, MeetingInfo, MeetingStatus


@pytest.fixture
def completion_environment(monkeypatch, tmp_path):
    saved = []
    session_events = []

    class Session:
        def __enter__(self):
            session_events.append("open")
            return self

        def __exit__(self, exc_type, exc, traceback):
            session_events.append("close")
            return False

    meeting_repo = SimpleNamespace(update=lambda meeting: saved.append(deepcopy(meeting)))
    department = Department(id=1, name="Backend", drive_folder_id="meeting-recordings")
    monkeypatch.setattr(processing, "SessionLocal", Session)
    monkeypatch.setattr(processing, "get_meeting_repo", lambda db: meeting_repo)
    monkeypatch.setattr(
        processing, "get_department_repo",
        lambda db: SimpleNamespace(get_department_by_id=lambda department_id: department),
    )

    def connect_recordings(input_paths, output_path):
        Path(output_path).write_bytes(b"combined audio")

    def wav_to_mp3(audio_path):
        compressed_path = Path(audio_path).with_suffix(".mp3")
        compressed_path.write_bytes(b"compressed audio")
        return str(compressed_path)

    combine = Mock(side_effect=connect_recordings)
    compress = Mock(side_effect=wav_to_mp3)
    upload = Mock(return_value={"url": "https://drive.example/recording"})
    monkeypatch.setattr(processing.AudioEffects, "connect_recordings", combine)
    monkeypatch.setattr(processing.AudioConverter, "wav_to_mp3", compress)
    monkeypatch.setattr(processing, "upload_file", upload)
    meeting = MeetingInfo(
        department_id=1,
        author_id=1,
        author_nick="작성자",
        guild_id=123,
        status=MeetingStatus.PROCESSING,
        artifacts=Artifacts(),
    )
    return SimpleNamespace(
        meeting=meeting,
        base_path=str(tmp_path),
        saved=saved,
        session_events=session_events,
        combine=combine,
        compress=compress,
        upload=upload,
    )


def assert_failure_cleared(meeting):
    assert meeting.failure_code is None
    assert meeting.failure_message is None
    assert meeting.failed_at is None


@pytest.mark.asyncio
async def test_recording_completion_saves_audio_then_drive_then_stopped(completion_environment):
    env = completion_environment

    await processing._process_meeting_completion(env.meeting, env.base_path)

    assert [snapshot.status for snapshot in env.saved] == [
        MeetingStatus.PROCESSING, MeetingStatus.PROCESSING, MeetingStatus.STOPPED,
    ]
    audio, drive, completed = env.saved
    assert Path(audio.artifacts.audio_path).read_bytes() == b"combined audio"
    assert audio.artifacts.share_url is None
    assert drive.artifacts.audio_path == audio.artifacts.audio_path
    assert drive.artifacts.share_url == "https://drive.example/recording"
    assert completed.artifacts == drive.artifacts
    assert_failure_cleared(completed)
    assert env.meeting.status == MeetingStatus.STOPPED
    assert env.meeting.artifacts.transcript_path is None
    assert env.meeting.artifacts.summary_paths is None
    assert env.combine.call_count == env.compress.call_count == env.upload.call_count == 1
    assert env.session_events.count("open") == env.session_events.count("close")


@pytest.mark.asyncio
async def test_recording_combine_failure_is_saved_without_drive_upload(completion_environment):
    env = completion_environment
    env.combine.side_effect = RuntimeError("audio combine failed")

    await processing._process_meeting_completion(env.meeting, env.base_path)

    assert len(env.saved) == 1
    failure = env.saved[0]
    assert failure.status == MeetingStatus.FAILED
    assert failure.failure_code == MeetingFailureCode.RECORDING_COMBINE_FAILED
    assert failure.failure_message == "audio combine failed"
    assert failure.failed_at.tzinfo == timezone.utc
    assert failure.artifacts.audio_path is None
    assert failure.artifacts.share_url is None
    env.compress.assert_not_called()
    env.upload.assert_not_called()


@pytest.mark.asyncio
async def test_recording_upload_failure_keeps_audio_checkpoint(completion_environment):
    env = completion_environment
    env.upload.side_effect = RuntimeError("drive unavailable")

    await processing._process_meeting_completion(env.meeting, env.base_path)

    assert [snapshot.status for snapshot in env.saved] == [MeetingStatus.PROCESSING, MeetingStatus.FAILED]
    audio, failure = env.saved
    assert failure.failure_code == MeetingFailureCode.DRIVE_UPLOAD_FAILED
    assert failure.failure_message == "drive unavailable"
    assert failure.failed_at.tzinfo == timezone.utc
    assert failure.artifacts.audio_path == audio.artifacts.audio_path
    assert Path(failure.artifacts.audio_path).exists()
    assert failure.artifacts.share_url is None


@pytest.mark.asyncio
async def test_missing_drive_url_keeps_inner_and_outer_failure_checkpoints(completion_environment):
    env = completion_environment
    env.upload.return_value = {}

    await processing._process_meeting_completion(env.meeting, env.base_path)

    assert [snapshot.status for snapshot in env.saved] == [
        MeetingStatus.PROCESSING, MeetingStatus.FAILED, MeetingStatus.FAILED,
    ]
    inner, outer = env.saved[-2:]
    assert inner.failure_code == outer.failure_code == MeetingFailureCode.DRIVE_UPLOAD_FAILED
    assert inner.failure_message == "Google Drive upload did not return a share URL."
    assert outer.failure_message == "Failed to upload file to Google Drive."
    assert outer.failed_at >= inner.failed_at
    assert inner.artifacts == outer.artifacts


@pytest.mark.asyncio
@pytest.mark.parametrize("audio_exists,has_share_url", [(True, True), (True, False), (False, True), (False, False)])
async def test_completion_reuses_available_artifact_checkpoints(completion_environment, audio_exists, has_share_url):
    env = completion_environment
    previous_audio = Path(env.base_path) / "previous.wav"
    env.meeting.artifacts.audio_path = str(previous_audio)
    if audio_exists:
        previous_audio.write_bytes(b"previous audio")
    if has_share_url:
        env.meeting.artifacts.share_url = "https://drive.example/previous"

    await processing._process_meeting_completion(env.meeting, env.base_path)

    assert env.combine.call_count == (0 if audio_exists else 1)
    assert env.compress.call_count == env.upload.call_count == (0 if has_share_url else 1)
    assert len(env.saved) == 1 + int(not audio_exists) + int(not has_share_url)
    assert env.meeting.status == MeetingStatus.STOPPED
    if audio_exists:
        assert env.meeting.artifacts.audio_path == str(previous_audio)
    else:
        assert env.meeting.artifacts.audio_path != str(previous_audio)
        assert Path(env.meeting.artifacts.audio_path).exists()
    assert env.meeting.artifacts.share_url == (
        "https://drive.example/previous" if has_share_url else "https://drive.example/recording"
    )
    assert_failure_cleared(env.meeting)


@pytest.mark.asyncio
async def test_retry_stop_clears_failure_before_work_and_finishes_stopped(completion_environment):
    env = completion_environment
    env.meeting.status = MeetingStatus.FAILED
    env.meeting.failure_code = MeetingFailureCode.DRIVE_UPLOAD_FAILED
    env.meeting.failure_message = "previous upload failure"
    env.meeting.failed_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    env.meeting.artifacts.transcript_path = "preserved-transcript.txt"
    env.meeting.artifacts.summary_paths = ["preserved-summary.txt"]
    connect_recordings = env.combine.side_effect

    def check_processing_before_audio(input_paths, output_path):
        assert env.saved[0].status == MeetingStatus.PROCESSING
        assert_failure_cleared(env.saved[0])
        connect_recordings(input_paths, output_path)

    env.combine.side_effect = check_processing_before_audio
    await processing.retry_stop(object(), env.base_path, env.meeting)

    assert [snapshot.status for snapshot in env.saved] == [
        MeetingStatus.PROCESSING, MeetingStatus.PROCESSING,
        MeetingStatus.PROCESSING, MeetingStatus.STOPPED,
    ]
    assert_failure_cleared(env.meeting)
    assert env.meeting.artifacts.transcript_path == "preserved-transcript.txt"
    assert env.meeting.artifacts.summary_paths == ["preserved-summary.txt"]


@pytest.mark.asyncio
async def test_retry_stop_replaces_old_failure_with_current_stage_failure(completion_environment):
    env = completion_environment
    env.meeting.status = MeetingStatus.FAILED
    env.meeting.failure_code = MeetingFailureCode.DRIVE_UPLOAD_FAILED
    env.meeting.failure_message = "old drive failure"
    env.meeting.failed_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    env.combine.side_effect = RuntimeError("new combine failure")

    await processing.retry_stop(object(), env.base_path, env.meeting)

    assert [snapshot.status for snapshot in env.saved] == [MeetingStatus.PROCESSING, MeetingStatus.FAILED]
    assert_failure_cleared(env.saved[0])
    assert env.saved[-1].failure_code == MeetingFailureCode.RECORDING_COMBINE_FAILED
    assert env.saved[-1].failure_message == "new combine failure"
    assert env.saved[-1].failed_at > datetime(2026, 1, 1, tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_once_done_schedules_completion_after_sink_cleanup(completion_environment, monkeypatch):
    env = completion_environment
    env.meeting.status = MeetingStatus.RECORDING
    sink = SimpleNamespace(meeting_info=env.meeting, base_path=env.base_path, finished=False)
    sink.cleanup = Mock(side_effect=lambda: setattr(sink, "finished", True))
    bot = SimpleNamespace(loop=object())
    voice_channel = object()
    scheduled = []

    def schedule(coroutine, loop):
        assert sink.finished is True
        assert loop is bot.loop
        scheduled.append(coroutine)

    monkeypatch.setattr(processing.asyncio, "run_coroutine_threadsafe", schedule)
    processing.once_done(None, sink, bot, voice_channel)
    sink.cleanup.assert_called_once_with()
    assert env.saved == []
    assert len(scheduled) == 1

    await scheduled[0]

    assert [snapshot.status for snapshot in env.saved] == [
        MeetingStatus.PROCESSING, MeetingStatus.PROCESSING,
        MeetingStatus.PROCESSING, MeetingStatus.STOPPED,
    ]
    assert_failure_cleared(env.meeting)


@pytest.mark.asyncio
async def test_once_done_unfinished_sink_reconnects_without_changing_meeting_state(completion_environment, monkeypatch):
    env = completion_environment
    env.meeting.status = MeetingStatus.RECORDING
    before = deepcopy(env.meeting)
    # Preserve the existing unfinished-sink branch without changing real sink cleanup semantics.
    sink = SimpleNamespace(meeting_info=env.meeting, base_path=env.base_path, finished=False, cleanup=Mock())
    bot = SimpleNamespace(loop=object())
    voice_channel = object()
    scheduled = []
    sleep = AsyncMock()
    reconnect = AsyncMock()
    monkeypatch.setattr(processing.asyncio, "run_coroutine_threadsafe", lambda coroutine, loop: scheduled.append(coroutine))
    monkeypatch.setattr(processing.asyncio, "sleep", sleep)
    monkeypatch.setattr(processing, "reconnect", reconnect)

    processing.once_done(RuntimeError("connection lost"), sink, bot, voice_channel)
    await scheduled[0]

    sleep.assert_awaited_once_with(5)
    reconnect.assert_awaited_once_with(bot, sink, env.meeting, voice_channel, processing.once_done)
    assert env.saved == []
    assert env.meeting == before
    env.combine.assert_not_called()
    env.upload.assert_not_called()


def test_update_meeting_status_keeps_failed_details_and_saves_once(completion_environment):
    env = completion_environment
    env.meeting.failure_code = MeetingFailureCode.STT_FAILED
    env.meeting.failure_message = "existing details"
    env.meeting.failed_at = datetime(2026, 1, 1, tzinfo=timezone.utc)

    processing._update_meeting_status(env.meeting, MeetingStatus.FAILED)

    assert len(env.saved) == 1
    assert env.meeting.status == MeetingStatus.FAILED
    assert env.meeting.failure_code == MeetingFailureCode.STT_FAILED
    assert env.meeting.failure_message == "existing details"
    assert env.meeting.failed_at == datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert env.session_events == ["open", "close"]
