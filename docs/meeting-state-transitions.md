# 회의 처리 상태 전이 규칙

HGMPT-223 R12의 기준은 `release` 커밋 `336d56f`이다. 수동 API와 녹음 완료 후처리는
`core/services/meeting_state.py`의 공통 함수를 사용한다. 각 경로의 성공 상태와 실패 코드,
산출물 갱신, DB 저장 시점은 기존 동작을 유지한다.

## 공통 갱신 규칙

| 호출 | 상태 | 실패 정보 | 저장 |
|---|---|---|---|
| `set_meeting_status(meeting, status)` | 전달한 상태 | `FAILED` 이외이면 `failure_code`, `failure_message`, `failed_at`을 모두 초기화한다. `FAILED`이면 기존 값을 보존한다. | 메모리만 변경 |
| `mark_meeting_processing(meeting, repo)` | `PROCESSING` | 실패 정보 세 필드 초기화 | 저장소가 있으면 변경 후 `update()` 한 번 |
| `mark_meeting_failed(meeting, code, error, repo)` | `FAILED` | 코드 정규화, `str(error)` 앞 500자, UTC 현재 시각으로 새로 기록 | 저장소가 있으면 변경 후 `update()` 한 번 |

- 실패 메시지의 공백과 줄바꿈은 제거하지 않는다. 알 수 없는 실패 코드는 `UNKNOWN_FAILED`로 기록한다.
- `failure_code_from_exception(default_code, error)`는 예외의 `failure_code` 속성이 없을 때만 기본 코드를 쓴다. 속성이 있지만 값이 잘못되었다면 `UNKNOWN_FAILED`를 쓴다.
- 공통 함수는 세션을 열지 않고 산출물·참여자·회의 식별 정보를 변경하지 않는다.
- 저장 오류는 호출자에게 전파된다. 이미 변경한 메모리 객체를 자동으로 되돌리지는 않는다.
- 이전 상태에 따른 새 제한은 추가하지 않는다. 재처리 허용 여부와 호출 시점은 기존 진입 경로가 결정한다.

## 경로별 상태와 실패 코드

| 경로 | 시작 | 성공 | 실패 |
|---|---|---|---|
| 녹음 시작 | 새 `MeetingInfo` 생성 | `RECORDING` | 기존 녹음 시작 처리 유지 |
| 녹음 완료 콜백의 완료 분기 / `retry_stop` | `PROCESSING` 저장 | 병합·Drive 업로드 후 `STOPPED` | 병합: `RECORDING_COMBINE_FAILED`, Drive: `DRIVE_UPLOAD_FAILED` |
| 수동 전사 API | 요청 수락 시 `PROCESSING` 저장·백그라운드 작업 예약 | `speech_to_text`에서 `TRANSCRIBED` | 음원 없음·일반 전사 오류: `MANUAL_TRANSCRIBE_FAILED`, 오류 문자열에 `empty text` 포함: `STT_EMPTY_RESULT` |
| 수동 요약 API | 요청 수락 시 `PROCESSING` 저장·백그라운드 작업 예약 | `summarize_text`에서 `SUMMARIZED` | 전사 파일 없음·요약 처리 오류: `MANUAL_SUMMARY_FAILED` |
| Asana 업로드 | `PROCESSING` 저장 | 작업 URL 기록 후 `UPLOADED` | 설정 누락: `ASANA_CONFIG_MISSING`, 작업 생성 오류: `ASANA_TASK_CREATE_FAILED` 또는 예외의 구체적 코드 |
| Plane 업로드 | `PROCESSING` 저장 | 작업 URL 기록 후 `UPLOADED` | 설정 누락: `PLANE_CONFIG_MISSING`, 작업 생성 오류: `PLANE_WORK_ITEM_CREATE_FAILED` 또는 예외의 구체적 코드 |

자동 녹음 후처리는 전사·요약·업무 도구 업로드를 자동으로 실행하지 않는다. 성공 상태 `STOPPED`를
수동 처리의 `TRANSCRIBED`, `SUMMARIZED`, `UPLOADED`와 구분한다. 녹음 워커의
`BotState.READY/RECORDING`은 별도 수명주기이며 이 공통 규칙의 대상이 아니다.

수동 전사 실패는 기존처럼 오류 문자열로 분류하며 예외의 `failure_code` 속성을 사용하지 않는다.
수동 요약 실패도 `MANUAL_SUMMARY_FAILED`를 사용한다. 업로드 API는 처리 함수의 예외를
HTTP 오류로 변환하며 이미 기록된 구체적 실패 정보를 덮어쓰지 않는다.

## 저장·재시도 경계

- 녹음 후처리는 새 음원 경로, 새 Drive URL, 최종 `STOPPED`를 각각 저장한다. 진입 시의
  `PROCESSING` 저장도 유지한다. 실제 파일이 존재하는 음원 경로와 `None`이 아닌 Drive URL은 재사용한다.
- Drive 응답에 URL이 없으면 업로드 함수가 실패를 저장하고 예외를 발생시킨다. 완료 함수는 이를
  잡아 다시 실패를 저장한다. 마지막 오류 메시지와 기존 두 번의 저장을 유지한다.
- 녹음 완료 콜백의 미완료 분기는 재연결하며 새 상태를 저장하지 않는다. 콜백의 `error` 인자 및
  실제 sink의 `cleanup()` 동작도 변경하지 않는다.
- 수동 API 요청과 `speech_to_text`·`summarize_text` 내부의 `PROCESSING` 저장을 각각 유지한다.
  STT·LLM 호출 중에는 기존처럼 DB 세션을 닫고, 성공 또는 실패 저장 시 새 세션을 연다.
- `speech_to_text`·`summarize_text` 자체는 처리 예외를 재전파하고 수동 백그라운드 함수가 실패를 기록한다.
  기존 예외 포착 범위와 파일 읽기·정리 순서는 유지한다.
- `MeetingRepository`의 저장 방식, `update_meeting_status_and_artifacts()`의 반환값과 갱신 범위는 변경하지 않는다.

## 회귀 검증 기준

| 테스트 | 검증 내용 |
|---|---|
| `tests/test_meeting_state.py` | 실패 정보 초기화·보존, 코드 정규화, 메시지 길이와 공백, UTC 시각, 저장 횟수·오류 전파, 저장소 왕복 |
| `tests/test_meeting_completion.py` | 자동 완료와 재시도의 상태·산출물 저장 순서, 실패 코드, 산출물 재사용, 콜백 분기 |
| `tests/test_manual_meeting_processing.py` | 수동 전사·요약의 성공·실패 코드, 누락 데이터 처리, 외부 처리 중 세션 경계 |
| `tests/test_processing.py`, `tests/test_meetings.py`, `tests/test_bot_meeting.py` | 기존 전사·요약·업로드, HTTP 응답·작업 예약, 녹음 시작·종료 동작 |

외부 서비스는 테스트에서 mock/fake로 대체한다. 기존 `bot_commands.processing`의 공개 상태 함수
import 경로는 호환성을 위해 유지하며, 수동 API는 공통 서비스에서 직접 가져온다.
