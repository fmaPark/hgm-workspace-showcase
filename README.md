# hgm_workspace 코드 발췌본

게임 개발 연합동아리의 내부 업무 플랫폼 **hgm_workspace**(2026.01부터 운영 중)는 비공개 저장소에서 개발하고 있습니다. 이 저장소는 그중 인증·권한 제어, 전자결재, 회의록 재시도 흐름, 배포 검증, AI 개발 방식에 해당하는 코드와 테스트를 골라 옮긴 열람용 발췌본입니다.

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

### 3. 전자결재 — 결재 본문을 데이터로

| 파일 | 내용 |
|---|---|
| [`frontend/components/approval-form-renderer.tsx`](frontend/components/approval-form-renderer.tsx), [`frontend/lib/approval/`](frontend/lib/approval) | JSON Schema 동적 폼(RJSF)으로 결재 본문 입력 · 검증, 관리자용 양식 빌더 직렬화 |
| [`frontend/components/approval-line-editor.tsx`](frontend/components/approval-line-editor.tsx), [`frontend/lib/approval/approver-roles.ts`](frontend/lib/approval/approver-roles.ts) | 결재선을 고정 담당자와 기안자 기준 상위자(팀장 → 본부장 → 부회장 → 회장)로 나눠 지정 |
| [`core/services/approval_format_service.py`](core/services/approval_format_service.py) | 결재 양식 저장 · 검증 |

관리자가 양식 빌더로 결재 양식을 직접 등록하므로, 양식을 추가할 때 개발 배포가 필요 없습니다.

### 4. 회의록 — 실패한 단계부터 다시 실행

[`core/services/meeting_state.py`](core/services/meeting_state.py), [`docs/meeting-state-transitions.md`](docs/meeting-state-transitions.md)

처리 상태를 STT 변환과 AI 요약 두 단계로 나눴습니다. 실패하면 어느 단계에서 실패했는지 보여 주고, 실패한 단계부터 다시 실행합니다.

### 5. 배포 검증 — PR 하나를 검증 단위로

[`.github/workflows/qa-gate.yml`](.github/workflows/qa-gate.yml), [`.github/scripts/`](.github/scripts)

`qa:ready` → `qa:deploy`(테스트 서버) → `qa:passed` 라벨 흐름으로 PR을 검증하고, 머지가 곧 배포가 됩니다.

- `qa:passed`는 테스트 서버에 배포된 커밋에만 승인으로 기록합니다. 그 뒤 새 커밋이 올라오면 승인을 해제해, 검수한 코드와 배포되는 코드가 달라지지 않게 했습니다.
- 게이트는 `pull_request_target`으로 base 브랜치의 워크플로와 스크립트만 실행합니다. PR이 게이트 스크립트를 고쳐 스스로 통과하지 못하게 하려는 설계입니다.
- 라벨 판정 규칙은 [`.github/scripts/tests/`](.github/scripts/tests)의 셸 테스트로 확인합니다.

### 6. AI 개발 방식

[`AGENTS.md`](AGENTS.md), [`.claude/skills/`](.claude/skills)

DB 설계, 화면 구조, 디자인 패턴은 사람이 정하고 구현 코드는 AI에 맡깁니다. 규칙 파일로 AI의 작업 범위를 정하고, PR 설명과 버그 리포트는 스킬로 형식을 맞춥니다.

## 기술

Next.js · React · TypeScript · Zustand · TanStack Query · RJSF · FastAPI · SQLAlchemy · PostgreSQL · GitHub Actions

---

열람용으로 공개한 발췌본입니다. 코드의 권리는 hgm_workspace 개발팀에 있습니다.
