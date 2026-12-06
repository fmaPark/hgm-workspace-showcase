# hgm_workspace 코드 발췌본

게임 개발 연합동아리의 내부 업무 플랫폼 **hgm_workspace**(2026.01부터 운영 중)는 비공개 저장소에서 개발하고 있습니다. 이 저장소는 그중 주요 기능 모듈의 코드와 테스트를 골라 옮긴 열람용 발췌본입니다.

- 원본의 폴더 경로를 유지했습니다. import는 원본 기준이라 이 저장소만으로는 실행되지 않습니다.
- 모듈별 동작은 함께 옮긴 테스트 코드로 확인할 수 있습니다.

화면 캡처는 [docs/screenshots.md](docs/screenshots.md)에서 볼 수 있습니다.

## 서비스 구성

```mermaid
flowchart TB
  fe["<b>Next.js 16 정적 export</b><br/>공용 셸 · 권한 게이트<br/>TanStack Query · axios 401 갱신 큐"]
  ci["<b>GitHub Actions</b><br/>pytest · vitest<br/>Alembic 단일 head 검사"]
  subgraph SRV["운영 서버 · Docker Compose"]
    nginx["Nginx<br/>정적 파일 · /api 프록시"]
    mig["db_migration<br/>alembic upgrade head"]
    subgraph API["FastAPI"]
      authz{{"has_permission<br/>권한 레지스트리 인가"}}
      mods["모듈 라우터<br/>회의록 · 전자결재<br/>회원·권한 · 학습"]
      workers[["asyncio 워커<br/>외부 동기화 · 알림"]]
      bot[["Discord 봇<br/>회의 녹음"]]
      sched[["APScheduler<br/>일일 DB 백업"]]
    end
    pg[("PostgreSQL 16<br/>데이터 · 잡 큐 · 이력")]
  end
  ext1["STT · Gemini"]
  discord["Discord"]
  drive["Google Drive"]
  plane["Plane"]
  fe -->|HTTPS| nginx --> authz --> mods
  ci ---->|SSH 배포| mig --> pg
  mods --> pg
  mods ----> ext1
  mods -->|회의록 업로드| plane
  pg -->|잡 처리| workers
  workers --> discord & drive & plane
  bot --> discord
  sched -->|pg_dump| drive
```

회의록, 전자결재, 회원·권한 관리, 학습 기능이 하나의 권한 체계와 조직도를 공유합니다. 조직도에 인원을 배정하면 플랫폼 권한과 외부 도구 권한이 자동으로 부여됩니다.

## 기능 모듈

| # | 모듈 | 내용 | 주요 경로 |
|---|---|---|---|
| 1 | 팀 AI 개발 체계 | 도구별 AI 규칙 파일을 단일 원본에서 생성, 리뷰 봇 평가 · 측정 | [`teamai/`](teamai) |
| 2 | 인증 | Discord OAuth 로그인, JWT access · refresh · 가입 티켓 발급과 검증 | [`api/authentication.py`](api/authentication.py), [`frontend/lib/stores/`](frontend/lib/stores) |
| 3 | 권한 제어 | 기능 단위 권한 → 권한 세트 → 역할 구조의 RBAC, 서버 · 화면 공용 권한 검사 | [`core/permission_registry.py`](core/permission_registry.py), [`api/access_policies/`](api/access_policies) |
| 4 | 권한 변경 동기화 | 역할 변경 · 변경 이력 · 외부 도구 동기화 예약의 단일 트랜잭션 처리, 동시 요청 병합 | [`core/services/permission_outbox.py`](core/services/permission_outbox.py) |
| 5 | 전자결재 | JSON Schema 기반 결재 양식, 기안자 기준 결재선 지정 | [`frontend/lib/approval/`](frontend/lib/approval) |
| 6 | 회의록 | Discord 녹음 → STT → AI 요약 → Plane 업로드 흐름, 실패 단계 재실행, 조직 범위 기준 열람 | [`frontend/components/summarize/`](frontend/components/summarize), [`core/services/meeting_scope.py`](core/services/meeting_scope.py) |
| 7 | QA 게이트 | 라벨 기반 PR 단위 검증, 검수 커밋과 배포 커밋 일치 검사 | [`.github/workflows/qa-gate.yml`](.github/workflows/qa-gate.yml) |
| 8 | 보안 검사 | 비밀값 탐지, 정적 분석, 의존성 취약점 점검 CI | [`.github/workflows/security.yml`](.github/workflows/security.yml) |

## 모듈 상세

### 1. 팀 AI 개발 체계 (teamai)

원본에서는 별도 저장소 `hgm-workspace-teamai`를 `teamai/` 서브모듈로 연결해 사용합니다. 이 저장소에는 같은 경로에 일반 폴더로 포함했습니다.

팀원별로 다른 AI 도구(Claude Code, Codex CLI, Antigravity CLI)가 동일한 규칙 · 스킬 · 도메인 용어를 참조하도록, 규칙 원본을 teamai에서 단일 관리합니다.

```mermaid
flowchart LR
  src["팀 규칙 저장소 teamai<br/>규칙 · 스킬 · 용어집 원본"] -->|sync.py 자동 생성| gen["도구별 규칙 파일<br/>AGENTS.md · .claude/skills"]
  gen --> tools["Claude Code · Codex CLI · Antigravity CLI"]
  src -->|같은 원본| bot["PR 리뷰 봇"]
```

| 경로 | 내용 |
|---|---|
| [`teamai/AGENTS.md`](teamai/AGENTS.md), [`teamai/rules/`](teamai/rules) | 공통 에이전트 규칙과 파트별 규칙. 규칙 ID, 근거, 적용 범위, 필수 · 권장 수준, Bad · Good 예시로 구성 |
| [`teamai/skills/`](teamai/skills) | PR 설명, 버그 리포트 작성 스킬 |
| [`teamai/docs/glossary/`](teamai/docs/glossary) | 도메인 용어와 테이블 · 컬럼 매핑 |
| [`teamai/adapters/sync.py`](teamai/adapters/sync.py) | 원본 규칙에서 도구별 규칙 파일 생성 |
| [`teamai/eval/`](teamai/eval) | 리뷰 봇 평가 데이터셋 정제와 재현 스크립트 |
| [`teamai/metrics/`](teamai/metrics) | 첫 리뷰 소요 시간, 리뷰 봇 지적 채택률 · 오탐률 측정 스크립트 |
| [`teamai/docs/learnings/`](teamai/docs/learnings), [`teamai/.github/ISSUE_TEMPLATE/`](teamai/.github/ISSUE_TEMPLATE) | AI 도구 사용 사례 수집 이슈 폼과 정리 문서 |

**도구별 규칙 파일 생성**

도구마다 규칙 파일 경로와 import 문법이 다르고(Codex는 import 미지원), 심링크는 Windows에서 관리자 권한이 필요합니다. 그래서 sync 스크립트로 규칙 파일을 생성합니다.

- 루트 [`AGENTS.md`](AGENTS.md)(공통 · 백엔드 · 보안 · QA 규칙), `frontend/AGENTS.md`(프론트엔드 규칙), [`.claude/skills/`](.claude/skills)가 생성 결과입니다.
- 생성 파일 첫 줄에 생성 표시를 넣고, 표시가 없는 파일은 덮어쓰지 않습니다. 규칙 수정은 teamai 저장소 PR로만 합니다.
- 도구의 규칙 파일 크기 한도(Antigravity 파일당, Codex 합계)를 넘으면 생성을 중단하고, 팀 예산을 넘으면 경고합니다.
- `--check` 옵션은 생성 파일과 원본의 일치 여부만 검사합니다.

**리뷰 봇 평가와 측정**

PR 코드리뷰 봇도 teamai 규칙 원본을 기준으로 리뷰합니다.

- 평가: 과거 PR을 수정 이력 없이 테스트 저장소에 스냅샷 PR로 재현하고, 리뷰 봇 지적을 당시 사람 리뷰 지적과 비교해 적중 · 부분 적중 · 놓침 · 정답 외 지적으로 판정합니다. 지적마다 diff만으로 탐지 가능한지, 주변 코드 맥락이 필요한지 탐지 난이도를 분류합니다.
- 측정: 도입 전후 첫 리뷰 소요 시간과, PR 작성자 리액션 기준 리뷰 봇 지적 채택률 · 오탐률을 집계합니다.

### 2. 인증

| 파일 | 내용 |
|---|---|
| [`api/authentication.py`](api/authentication.py) | access · refresh · 가입 티켓을 `token_type`으로 구분해 발급 · 검증. 용도가 다른 토큰의 API 호출 거부 |
| [`api/routes/auth.py`](api/routes/auth.py) | Discord OAuth 로그인, 토큰 갱신, 가입 절차 |
| [`frontend/lib/stores/auth-store.ts`](frontend/lib/stores/auth-store.ts) | 로그인 상태 · 사용자 권한 저장, 권한 보유 판정 |
| [`frontend/lib/api/client.ts`](frontend/lib/api/client.ts) | 공용 API 클라이언트. 요청별 토큰 주입, 갱신 요청은 refresh token 별도 처리 |
| [`frontend/app/auth/callback/page.tsx`](frontend/app/auth/callback/page.tsx) | OAuth 콜백 처리 |

테스트: `tests/test_auth*.py`, `frontend/lib/api/client.test.ts`, `frontend/lib/stores/auth-store.test.ts`

### 3. 권한 제어

API 권한과 화면 버튼 · 메뉴를 하나의 기능 단위 권한으로 정의합니다. 권한을 권한 세트로 묶어 역할에 할당하고, 역할은 소속 · 직무 · 직책 · 회원 상태에 연결합니다. 서버와 화면은 같은 권한 키로 검사합니다.

| 파일 | 내용 |
|---|---|
| [`core/permission_registry.py`](core/permission_registry.py) | 권한 키 정의(예: `meeting:summarize`)와 설명, 기능 영역 |
| [`core/services/permission_resolution.py`](core/services/permission_resolution.py) | 사용자 → 역할 → 권한 세트 → 권한 순서의 유효 권한 계산, 변경 전후 차이와 영향 사용자 산출 |
| [`api/access_policies/common.py`](api/access_policies/common.py) | 라우트 공용 권한 검사 의존성 `has_permission` |
| [`api/access_policies/`](api/access_policies) | 회의록 · 조직 · 학습 기능별 접근 정책, 조직 범위 기준 조회 · 수정 제한 |
| [`core/services/rbac_service.py`](core/services/rbac_service.py), [`rbac_mutation_service.py`](core/services/rbac_mutation_service.py), [`core/persistence/rbac_repo.py`](core/persistence/rbac_repo.py) | 역할 · 권한 세트 관리 |
| [`frontend/registry/default/blocks/permission-gate.tsx`](frontend/registry/default/blocks/permission-gate.tsx) | 권한 기반 화면 요소 노출 컴포넌트 |
| [`frontend/registry/default/blocks/auth-guard.tsx`](frontend/registry/default/blocks/auth-guard.tsx), [`frontend/lib/auth/access-guard.ts`](frontend/lib/auth/access-guard.ts) | 로그인 · 권한 가드. 사용자 정보 동기화 전 판정 보류로 오차단 방지 |
| [`docs/auth-access-policies.md`](docs/auth-access-policies.md) | 인증 · 접근 정책 구조 문서 |

화면 가드는 노출 제어용이고, 접근 허용 여부는 서버가 최종 판단합니다. 서버 검사가 화면 가드와 다른 권한을 확인하던 경로를 코드 리뷰에서 발견해 서버 검사를 일치시켰고, 이후 이런 경계 조건은 [`tests/test_auth_policy_boundaries.py`](tests/test_auth_policy_boundaries.py)로 검증합니다.

### 4. 권한 변경 동기화

역할 · 권한 세트가 바뀌면 Google Drive · Plane 권한도 갱신해야 합니다. 외부 API는 실패하거나 지연될 수 있으므로, 변경 시점에는 동기화 작업을 아웃박스 테이블에 예약하고 실제 반영은 워커가 처리합니다.

| 파일 | 내용 |
|---|---|
| [`core/services/rbac_triggers.py`](core/services/rbac_triggers.py) | 역할 변경, 권한 변경 이력, 동기화 작업 예약을 커밋 없이 이어 단일 트랜잭션으로 처리. 실패 시 전체 롤백 |
| [`core/services/permission_change_history.py`](core/services/permission_change_history.py) | 변경자, 변경 대상, 추가 · 제거된 권한 이력 기록 |
| [`core/services/permission_outbox.py`](core/services/permission_outbox.py) | 사용자 · 외부 도구별 대기 작업 병합 예약 |

`SELECT ... FOR UPDATE`는 아직 존재하지 않는 행을 잠그지 못합니다. 그래서 "조회 후 없으면 INSERT" 방식에서는 같은 사용자를 동시에 변경하는 두 요청이 모두 대기 작업이 없다고 판단하고, 한쪽이 unique 제약 위반으로 실패하면서 같은 트랜잭션의 역할 변경과 이력까지 롤백됩니다. 대기 상태에만 적용한 부분 unique index를 기준으로 `INSERT ... ON CONFLICT`를 사용해, 나중에 들어온 요청을 기존 대기 작업에 병합하도록 변경했습니다.

테스트: [`tests/test_permission_outbox_concurrency_postgres.py`](tests/test_permission_outbox_concurrency_postgres.py)(실제 PostgreSQL 동시 요청 재현), `tests/test_permission_outbox.py`, `tests/test_permission_change_history.py`

### 5. 전자결재

| 파일 | 내용 |
|---|---|
| [`frontend/components/approval-form-renderer.tsx`](frontend/components/approval-form-renderer.tsx), [`frontend/lib/approval/`](frontend/lib/approval) | JSON Schema 동적 폼(RJSF) 기반 결재 본문 입력 · 검증, 관리자 양식 빌더 직렬화 |
| [`frontend/components/approval-line-editor.tsx`](frontend/components/approval-line-editor.tsx), [`frontend/lib/approval/approver-roles.ts`](frontend/lib/approval/approver-roles.ts) | 결재선 지정. 고정 담당자와 기안자 기준 상위자(팀장 → 본부장 → 부회장 → 회장) 구분 |
| [`core/services/approval_format_service.py`](core/services/approval_format_service.py) | 결재 양식 저장 · 검증 |

결재 본문을 자유 텍스트 대신 스키마 기반 데이터로 저장해 금액 집계와 항목 검증이 가능합니다.

### 6. 회의록

Discord 음성 회의를 녹음하면 STT 변환과 AI 요약을 거쳐 회의록을 만들고, 결과를 업무 도구(Plane)에 업로드합니다.

| 파일 | 내용 |
|---|---|
| [`frontend/components/summarize/`](frontend/components/summarize) | 요약 설정 모달. STT 변환 · AI 요약 · Plane 업로드 단계별 상태 표시와 실행, 프롬프트 선택 |
| [`core/services/meeting_state.py`](core/services/meeting_state.py), [`docs/meeting-state-transitions.md`](docs/meeting-state-transitions.md) | 처리 상태 전이와 단계별 실패 코드 |
| [`core/services/meeting_scope.py`](core/services/meeting_scope.py) | 조직도 기준 회의록 열람 범위 계산(배정 부서, 소속 팀 · 본부 하위 전체, 전체) |
| [`api/access_policies/meeting.py`](api/access_policies/meeting.py) | 회의록 조회 · 수정 API 접근 정책 |

- 처리 상태를 STT 변환과 AI 요약 두 단계로 분리했습니다. 실패 시 실패한 단계를 표시하고, 완료된 단계의 산출물은 재사용해 실패한 단계부터 재실행합니다.
- 열람 범위는 사용자의 조직 배정에서 가장 가까운 팀 · 본부를 찾아 하위 조직 전체로 계산합니다. 경로에 해당 조직 유형이 없으면 범위를 넓히지 않고 제외해, 상위 조직에 직접 배정된 사용자의 권한이 확대되지 않게 했습니다.

테스트: [`tests/test_meeting_completion.py`](tests/test_meeting_completion.py)(산출물 재사용과 저장 순서), [`tests/test_meeting_scope.py`](tests/test_meeting_scope.py), `tests/test_meeting_state.py`

### 7. QA 게이트

[`.github/workflows/qa-gate.yml`](.github/workflows/qa-gate.yml), [`.github/scripts/`](.github/scripts)

`qa:ready` → `qa:deploy`(테스트 서버) → `qa:passed` 라벨 순서로 PR 단위 검증을 거친 뒤 머지하면 배포됩니다.

- `qa:passed`는 테스트 서버에 배포된 커밋에만 승인으로 기록합니다. 이후 새 커밋이 추가되면 승인을 해제해 검수 커밋과 배포 커밋의 불일치를 막습니다.
- `pull_request_target`으로 base 브랜치의 워크플로와 스크립트만 실행해, PR이 게이트 스크립트를 수정해 통과하는 경로를 차단합니다.
- 라벨 판정 규칙은 [`.github/scripts/tests/`](.github/scripts/tests) 셸 테스트로 검증합니다.

### 8. 보안 검사

[`.github/workflows/security.yml`](.github/workflows/security.yml), [`.gitleaks.toml`](.gitleaks.toml), [`.bandit.yaml`](.bandit.yaml)

로컬 pre-commit 훅은 `--no-verify`로 건너뛸 수 있으므로, 동일한 도구와 설정으로 CI에서 전체 파일을 재검사합니다.

- 비밀값 탐지: gitleaks로 작업 트리와 커밋 이력 검사. 정기 실행 시 모든 원격 브랜치 이력 대상
- 정적 분석: Python은 bandit, Python · JavaScript · TypeScript는 semgrep. semgrep은 지표 전송을 끄고, PR에서는 base 커밋 이후 신규 문제만 판정
- 의존성 취약점: pip-audit, npm audit
- 정기 검사 실패 시 이슈 자동 생성 · 갱신
- 오탐은 규칙을 비활성화하지 않고 사유와 함께 allowlist에 최소 범위로 등록

---

열람용으로 공개한 발췌본입니다. 코드의 권리는 hgm_workspace 개발팀에 있습니다.
