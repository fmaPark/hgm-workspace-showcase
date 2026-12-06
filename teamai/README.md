# hgm-workspace-teamai

HGM_workspace 팀 AI 베이스. 사용하는 툴(Claude Code, Codex CLI, Antigravity CLI)과 관계없이 같은 규칙·스킬·맥락으로 AI를 쓰기 위한 단일 진실 공급원(SSOT)이다.
[hgm-workspace](https://github.com/hoegidong-makgulli/hgm-workspace)에 `teamai/` 서브모듈로 연결되며, PR 코드리뷰 봇도 이 레포의 규칙을 기준으로 리뷰한다.

## 디렉터리 구조

```
hgm-workspace-teamai/
├── AGENTS.md            # 공통 에이전트 규칙 코어 (1-3)
├── rules/               # 파트별 규칙 (4-1)
│   ├── common/
│   ├── frontend/
│   ├── backend/
│   ├── security/
│   └── qa/
├── skills/              # SKILL.md 단위 스킬 (4-2)
├── agents/              # 리뷰어 등 페르소나
├── docs/
│   ├── glossary/        # 도메인 용어집 (4-3)
│   ├── learnings/       # 에이전트 활용 learnings (5-4)
│   └── rules/           # 파트별 규칙 예시 (4-1)
├── eval/                # 과거 PR 평가 데이터셋 (3-3, 4-4)
├── hooks/               # 세션·도구 이벤트 훅
├── adapters/            # 툴별 설정, sync 스크립트 (1-4b)
└── .github/
    ├── CODEOWNERS
    ├── ISSUE_TEMPLATE/  # Learning 이슈 폼 (5-4)
    └── workflows/       # 코드리뷰 Actions (5-2)
```

괄호 안 번호는 WBS 태스크 ID다.

## HGM_workspace 연결 방식

툴은 서브모듈(`teamai/`) 안의 규칙 파일을 자동으로 읽지 않는다. 그래서 **sync 스크립트가 teamai 내용을 HGM_workspace의 정해진 위치에 파일로 생성**한다 (HGMPT-226 조사 결과).

- import를 쓰지 않는 이유: Codex가 지원하지 않고, Claude(`@경로`)와 Antigravity(`@[이름](경로)`)의 문법이 달라 하나로 통일할 수 없음
- 심링크를 쓰지 않는 이유: Windows에서 관리자 권한·개발자 모드가 필요하고, Git이 텍스트 파일로 체크아웃할 수 있음

### 생성 위치

| 생성 파일 (HGM_workspace) | 내용 (teamai 원본) | 읽는 툴 |
|---|---|---|
| `AGENTS.md` | `AGENTS.md` + `rules/common` + `rules/backend` + `rules/security` + `rules/qa` | Claude Code, Codex, Antigravity |
| `frontend/AGENTS.md` | `rules/frontend` | Claude Code, Codex, Antigravity (frontend 작업 시) |
| `CLAUDE.md`, `frontend/CLAUDE.md` | `@AGENTS.md` 한 줄 | Claude Code |
| `.agents/skills/` | `skills/` | Codex, Antigravity |
| `.claude/skills/` | `skills/` | Claude Code |

- HGM_workspace는 루트에 BE 코드가, `frontend/`에 FE 코드가 있으므로 BE·공통 규칙은 루트, FE 규칙은 `frontend/`에 둔다. 루트 AGENTS.md는 하위 폴더 작업에도 함께 로드된다.
- `CLAUDE.md`는 `@AGENTS.md` 한 줄만 둔다. Claude Code는 같은 폴더에 CLAUDE.md가 있으면 AGENTS.md를 읽지 않고, AGENTS.md 직접 읽기는 v2.1.277 이상에서만 동작하기 때문이다.
- 기존 `frontend/CLAUDE.md`의 내용은 `rules/frontend`로 이관한 뒤(4-1a) 생성 파일로 대체한다.

### 운영 규칙

- **생성 파일은 HGM_workspace에 커밋한다.** clone 직후 별도 실행 없이 바로 동작하게 하기 위함이다.
- **생성 파일은 직접 수정하지 않는다.** 파일 상단에 자동 생성 표시를 넣고, 수정은 teamai에 PR로 한다.
- **sync는 서브모듈이 업데이트될 때 실행한다.** 서브모듈 업데이트 PR(Dependabot)에서 워크플로우가 sync를 돌려 생성 파일을 함께 커밋한다 (1-5).
- 개인 설정은 `CLAUDE.local.md` 등 각 툴의 로컬 파일을 쓰고 커밋하지 않는다.

### 파일 크기 예산

Antigravity는 규칙 파일 1개당 24,000바이트를 넘으면 잘리고, Codex는 규칙 합계 기본 32KiB까지 읽는다. 한글은 UTF-8에서 글자당 3바이트이므로 아래 예산을 지킨다.

| 생성 파일 | 원본 | 예산 |
|---|---|---|
| `AGENTS.md` (루트) | `AGENTS.md` (코어) | 4KB |
| | `rules/common` | 4KB |
| | `rules/backend` | 6KB |
| | `rules/security` | 3KB |
| | `rules/qa` | 3KB |
| | 합계 | 20KB 이내 |
| `frontend/AGENTS.md` | `rules/frontend` | 10KB 이내 |

상세 설명·예시가 길어지면 `docs/`로 분리하고, 규칙에는 핵심만 남긴다. PR 코드리뷰 봇은 생성 파일이 아니라 `rules/` 원본을 직접 읽으므로 이 예산의 영향을 받지 않는다.

### 대상 툴

- Claude Code, Codex CLI, Antigravity CLI
- Gemini CLI는 개인 구글 계정으로 사용할 수 없어 Antigravity CLI로 대체한다 (팀 서베이 결과로 확정 예정). Gemini CLI를 쓰는 경우 `context.fileName`을 `AGENTS.md`로 설정한다.
- 웹 기반 툴은 대상에서 제외한다.

## 기여 플로우

1. 규칙·스킬·learnings 추가 또는 변경을 이 레포에 PR로 제안한다 (누구나 가능).
2. [CODEOWNERS](.github/CODEOWNERS)에 지정된 영역 담당자가 리뷰한다.
3. 머지되면 HGM_workspace에 서브모듈 업데이트 PR이 생성되고, sync 결과가 함께 반영된다.

## 미결정 사항

- Gemini CLI → Antigravity CLI 대체 확정 (2-1 서베이 결과 반영)
- sync 스크립트 구현 방식과 Windows 동작 검증 (1-4b)
- 서브모듈 업데이트 시 sync 실행 워크플로우 (1-5)
