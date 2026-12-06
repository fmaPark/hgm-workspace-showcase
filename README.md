# hgm_workspace 코드 발췌본

게임 개발 연합동아리의 내부 업무 플랫폼 **hgm_workspace**(2026.01부터 운영 중)는 비공개 저장소에서 개발하고 있습니다. 이 저장소는 그중 인증·권한 제어, 권한 동기화, 전자결재, 회의록 재시도 흐름, 배포 검증, 보안 검사, AI 개발 방식에 해당하는 코드와 테스트를 골라 옮긴 열람용 발췌본입니다.

- 원본의 폴더 경로를 그대로 두었습니다. import는 원본 기준이라 이 저장소만으로는 실행되지 않습니다.
- 동작은 함께 옮긴 테스트로 확인할 수 있습니다.
- 전체 저장소는 요청하시면 읽기 권한으로 공유합니다.

## 서비스 구성

```mermaid
flowchart LR
  U[동아리원] --> FE[Next.js 정적 export]
  FE -->|JWT Bearer| NG[nginx]
  NG --> API[FastAPI]
  API --> DB[(PostgreSQL)]
  API -->|OAuth 로그인| DC[Discord]
  API -->|조직도 기반 권한 전파| EXT[Discord 역할 · Google Drive · Plane]
```

회의록, 전자결재, 회원·권한 관리, 학습 기능이 하나의 권한 체계와 조직도를 공유합니다. 조직도에 인원을 배정하면 플랫폼 안의 권한과 외부 도구 권한이 함께 정리됩니다.

## 읽는 순서

### 1. 인증 — JWT

| 파일 | 내용 |
|---|---|
| [`api/authentication.py`](api/authentication.py) | access · refresh · 가입 티켓을 토큰 종류(`token_type`)로 구분해 발급·검증. 다른 종류의 토큰으로 API를 호출하면 거부 |
| [`api/routes/auth.py`](api/routes/auth.py) | Discord OAuth 로그인, 토큰 갱신, 가입 진행 |
| [`frontend/lib/stores/auth-store.ts`](frontend/lib/stores/auth-store.ts) | 로그인 상태와 사용자 권한 보관, 권한 보유 여부 판정 |
| [`frontend/lib/api/client.ts`](frontend/lib/api/client.ts) | 요청마다 토큰을 붙이는 공용 API 클라이언트. 갱신 요청은 refresh token을 그대로 싣도록 분리 |
| [`frontend/app/auth/callback/page.tsx`](frontend/app/auth/callback/page.tsx) | OAuth 콜백 처리 |

테스트: `tests/test_auth*.py`, `frontend/lib/api/client.test.ts`, `frontend/lib/stores/auth-store.test.ts`

### 2. 권한 제어 — 서버와 화면이 같은 권한 키를 쓴다

권한은 **API 권한과 화면 버튼·메뉴를 묶은 기능 단위 item**으로 정의합니다. 권한을 권한 세트로 묶고, 권한 세트를 역할에, 역할을 소속·직무·직책·회원 상태 4축에 연결했습니다.

| 파일 | 내용 |
|---|---|
| [`core/permission_registry.py`](core/permission_registry.py) | 권한 item 정의(`meeting:summarize` 같은 키와 설명, 영역) |
| [`core/services/permission_resolution.py`](core/services/permission_resolution.py) | 사용자 → 역할 → 권한 세트 → 권한으로 실제 권한 계산, 변경 전후 차이와 영향받는 사용자 산출 |
| [`api/access_policies/common.py`](api/access_policies/common.py) | 라우트에 붙이는 공용 권한 검사 의존성 `has_permission` |
| [`api/access_policies/`](api/access_policies) | 회의록 · 조직 · 학습 기능별 접근 정책(조직 범위에 따른 조회·수정 제한) |
| [`core/services/rbac_service.py`](core/services/rbac_service.py), [`rbac_mutation_service.py`](core/services/rbac_mutation_service.py), [`core/persistence/rbac_repo.py`](core/persistence/rbac_repo.py) | 역할 · 권한 세트 관리 |
| [`frontend/registry/default/blocks/permission-gate.tsx`](frontend/registry/default/blocks/permission-gate.tsx) | 권한이 있을 때만 화면 요소를 보여 주는 공용 컴포넌트 |
| [`frontend/registry/default/blocks/auth-guard.tsx`](frontend/registry/default/blocks/auth-guard.tsx), [`frontend/lib/auth/access-guard.ts`](frontend/lib/auth/access-guard.ts) | 로그인 · 권한 가드. 사용자 정보가 동기화되기 전에는 판정을 미뤄 잘못된 차단을 막음 |
| [`docs/auth-access-policies.md`](docs/auth-access-policies.md) | 인증과 접근 정책 구조 설명 |

화면 가드는 사용자 편의를 위한 것이고, 최종 판단은 서버가 합니다. 화면에는 권한 가드가 있지만 서버는 다른 권한만 확인하던 경로를 리뷰에서 찾아 서버 검사를 맞춘 적이 있습니다. 이런 경계는 [`tests/test_auth_policy_boundaries.py`](tests/test_auth_policy_boundaries.py)로 고정했습니다.

### 3. 권한 변경과 외부 도구 동기화 — 같은 트랜잭션에서 예약

역할이나 권한 세트가 바뀌면 플랫폼 안의 권한뿐 아니라 Google Drive · Plane 권한도 따라 바뀌어야 합니다. 외부 API 호출은 실패하거나 느려질 수 있어서, 변경 시점에는 동기화 작업을 아웃박스 테이블에 예약만 하고 실제 반영은 워커가 맡습니다.

| 파일 | 내용 |
|---|---|
| [`core/services/rbac_triggers.py`](core/services/rbac_triggers.py) | 역할 변경, 권한 변경 이력, 동기화 작업 예약을 커밋 없이 이어 붙여 한 트랜잭션으로 처리. 중간에 실패하면 함께 되돌아감 |
| [`core/services/permission_change_history.py`](core/services/permission_change_history.py) | 누가 무엇을 바꿔 어떤 권한이 늘고 줄었는지 이력 기록 |
| [`core/services/permission_outbox.py`](core/services/permission_outbox.py) | 사용자 · 외부 도구별로 대기 중인 작업을 하나로 병합해 예약 |

아직 없는 행에는 `SELECT ... FOR UPDATE` 잠금이 걸리지 않습니다. 그래서 "조회 후 없으면 INSERT" 방식에서는 같은 사용자를 동시에 바꾸는 두 요청이 둘 다 작업이 없다고 판단할 수 있습니다. 그러면 한쪽이 unique 제약 위반으로 실패하면서 같은 트랜잭션의 역할 변경과 이력까지 되돌아갑니다. 대기 상태에만 거는 부분 unique index를 기준으로 `INSERT ... ON CONFLICT`를 써서, 늦게 온 요청이 기존 대기 작업에 병합되도록 바꿨습니다.

테스트: [`tests/test_permission_outbox_concurrency_postgres.py`](tests/test_permission_outbox_concurrency_postgres.py)(실제 PostgreSQL에서 동시 요청 재현), `tests/test_permission_outbox.py`, `tests/test_permission_change_history.py`

### 4. 전자결재 — 결재 본문을 데이터로

| 파일 | 내용 |
|---|---|
| [`frontend/components/approval-form-renderer.tsx`](frontend/components/approval-form-renderer.tsx), [`frontend/lib/approval/`](frontend/lib/approval) | JSON Schema 동적 폼(RJSF)으로 결재 본문 입력 · 검증, 관리자용 양식 빌더 직렬화 |
| [`frontend/components/approval-line-editor.tsx`](frontend/components/approval-line-editor.tsx), [`frontend/lib/approval/approver-roles.ts`](frontend/lib/approval/approver-roles.ts) | 결재선을 고정 담당자와 기안자 기준 상위자(팀장 → 본부장 → 부회장 → 회장)로 나눠 지정 |
| [`core/services/approval_format_service.py`](core/services/approval_format_service.py) | 결재 양식 저장 · 검증 |

결재 본문을 자유 텍스트가 아니라 스키마에 맞춘 데이터로 받아, 금액 집계와 항목 검증을 할 수 있게 했습니다.

### 5. 회의록 — 실패한 단계부터 다시 실행

[`core/services/meeting_state.py`](core/services/meeting_state.py), [`docs/meeting-state-transitions.md`](docs/meeting-state-transitions.md)

처리 상태를 STT 변환과 AI 요약 두 단계로 나눴습니다. 실패하면 어느 단계에서 실패했는지 보여 주고, 실패한 단계부터 다시 실행합니다.

### 6. 배포 검증 — PR 하나를 검증 단위로

[`.github/workflows/qa-gate.yml`](.github/workflows/qa-gate.yml), [`.github/scripts/`](.github/scripts)

`qa:ready` → `qa:deploy`(테스트 서버) → `qa:passed` 라벨 흐름으로 PR을 검증하고, 머지가 곧 배포가 됩니다.

- `qa:passed`는 테스트 서버에 배포된 커밋에만 승인으로 기록합니다. 그 뒤 새 커밋이 올라오면 승인을 해제해, 검수한 코드와 배포되는 코드가 달라지지 않게 했습니다.
- 게이트는 `pull_request_target`으로 base 브랜치의 워크플로와 스크립트만 실행합니다. PR이 게이트 스크립트를 고쳐 스스로 통과하지 못하게 하려는 설계입니다.
- 라벨 판정 규칙은 [`.github/scripts/tests/`](.github/scripts/tests)의 셸 테스트로 확인합니다.

### 7. 보안 검사 — 로컬 훅을 건너뛰어도 CI에서 다시

[`.github/workflows/security.yml`](.github/workflows/security.yml), [`.gitleaks.toml`](.gitleaks.toml), [`.bandit.yaml`](.bandit.yaml)

로컬 pre-commit 훅은 `--no-verify`로 건너뛸 수 있어서, 같은 도구와 설정으로 CI에서 전체 파일을 다시 검사합니다.

- 비밀값: gitleaks로 작업 트리와 커밋 이력을 함께 검사합니다. 정기 실행 때는 모든 원격 브랜치 이력을 봅니다.
- 정적 분석: Python은 bandit, Python · JavaScript · TypeScript는 semgrep으로 검사합니다. semgrep은 코드를 외부로 보내지 않도록 지표 전송을 끄고, PR에서는 base 커밋 이후 새로 생긴 문제만 판정합니다.
- 의존성: pip-audit와 npm audit으로 알려진 취약점이 있는 패키지를 찾습니다.
- 정기 검사가 실패하면 이슈를 자동으로 열거나 갱신합니다.
- 오탐은 규칙을 끄지 않고 allowlist에 이유와 함께 좁게 등록합니다.

### 8. AI 개발 방식

[`AGENTS.md`](AGENTS.md), [`.claude/skills/`](.claude/skills)

DB 설계, 화면 구조, 디자인 패턴은 사람이 정하고 구현 코드는 AI에 맡깁니다. 규칙 파일로 AI의 작업 범위를 정하고, PR 설명과 버그 리포트는 스킬로 형식을 맞춥니다.

## 기술

Next.js · React · TypeScript · Zustand · TanStack Query · RJSF · FastAPI · SQLAlchemy · PostgreSQL · GitHub Actions

---

열람용으로 공개한 발췌본입니다. 코드의 권리는 hgm_workspace 개발팀에 있습니다.
