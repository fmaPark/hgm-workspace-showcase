# adapters

툴별 설정과 sync 스크립트. 1-4b에서 구성한다.

sync 스크립트는 루트 README의 "생성 위치" 표대로 HGM_workspace에 파일을 생성한다.

## sync 스크립트 (`sync.py`)

### 실행

HGM_workspace 루트에서 실행한다.

```bash
python teamai/adapters/sync.py          # 생성 파일 갱신
python teamai/adapters/sync.py --check  # 최신 여부만 검사 (최신이 아니면 종료 코드 1, CI용)
python teamai/adapters/sync.py --check --strict  # 건너뛴 파일·스킬이 있어도 종료 코드 1
```

- Python 3.8 이상, 외부 패키지 없음. macOS에서는 `python3`, Windows에서는 `python`으로 실행한다.
- teamai를 서브모듈이 아닌 별도 폴더에 클론했다면 `--workspace`로 HGM_workspace 경로를 지정한다.
  `python adapters/sync.py --workspace <HGM_workspace 경로>`
- 생성 파일은 HGM_workspace에 커밋되어 있으므로 팀원이 평소에 직접 실행할 필요는 없다. 서브모듈 업데이트 시 워크플로우(1-5)가 실행한다.

### 동작

- 생성 파일 첫 줄에 `<!-- teamai:generated -->` 표시를 넣는다. 이 표시가 없는 기존 파일은 사람이 쓴 파일로 보고 덮어쓰지 않는다. 내용을 teamai로 옮긴 뒤 `--force`로 실행하면 덮어쓴다.
- `--check`는 건너뛴 파일을 경고로만 출력하고 종료 코드에 반영하지 않는다. `--strict`를 함께 주면 실패로 처리한다.
- `rules/<파트>/`의 `.md` 파일을 이름순으로 합친다. 각 폴더의 `README.md`, `.gitkeep`, `rules/` 바로 아래 파일은 제외한다.
- `skills/<이름>/SKILL.md`가 있는 폴더를 `.agents/skills/`와 `.claude/skills/`로 복사한다.
  - 복사한 스킬 목록을 각 폴더의 `.teamai-sync.json`에 기록하고, 그 스킬만 관리한다. 개인 스킬은 건드리지 않는다.
  - 같은 이름의 개인 스킬이 이미 있으면 덮어쓰지 않고 건너뛴다. `--force`로 실행하면 덮어쓴다.
  - teamai에서 삭제된 스킬은 다음 실행 때 함께 삭제한다.
- 파일 크기: 예산(루트 20KB, frontend 10KB)을 넘으면 경고, 툴 한도(Antigravity 파일당 24,000바이트, Codex 합계 32KiB)를 넘으면 오류로 중단한다.
- 줄바꿈은 LF로 고정해 OS에 따라 diff가 생기지 않게 한다. rules 파일의 BOM은 제거한다.

## 툴별 설정 절차 (6-1 셋업 가이드용 메모)

확인 환경: macOS, Claude Code 2.1.302, Codex CLI 0.163.0, Antigravity CLI 1.3.3 (2026-10-17)

생성 파일이 HGM_workspace에 커밋되어 있으면 세 툴 모두 별도 설정이 필요 없다. BE·공통 작업은 HGM_workspace 루트에서, FE 작업은 `frontend/`에서 툴을 실행한다.

| 툴 | 읽는 파일 | 추가 설정 | 로드 확인 방법 |
|---|---|---|---|
| Claude Code | `CLAUDE.md` → `@AGENTS.md`, `.claude/skills/` | 없음 | `/memory`에서 `CLAUDE.md` 아래 `AGENTS.md`가 `@-imported`로 표시되는지 확인 |
| Codex CLI | Git 루트부터 실행 폴더까지의 `AGENTS.md`, `.agents/skills/` | 없음 | "받은 프로젝트 지침의 제목을 알려줘"처럼 질문해 확인 |
| Antigravity CLI | `AGENTS.md`, `.agents/skills/` | 없음 | Codex와 동일 |

세 툴 모두 위 방법으로 teamai 규칙과 스킬 로드를 직접 확인했다. 1-4 description의 Gemini는 루트 README의 대상 툴 기준으로 Antigravity CLI로 확인했다.

### 주의 사항

- **Codex는 실행한 폴더 기준으로 규칙을 읽는다.** Git 루트에서 실행 폴더까지 내려오며 `AGENTS.md`를 읽으므로, 루트에서 실행하면 `frontend/AGENTS.md`(FE 규칙)를 읽지 않는다. FE 작업은 `frontend/`에서 실행한다. (루트·frontend 실행 각각 직접 확인)
- **Claude Code는 하위 폴더 규칙을 지연 로드한다.** `frontend/CLAUDE.md`는 세션 시작이 아니라 `frontend/`의 파일을 열 때 로드된다.
- **Claude Code 버전**: 생성된 `CLAUDE.md`가 `@AGENTS.md`를 import하므로 버전과 관계없이 동작한다.
- **Gemini CLI를 쓰는 경우** (대상 툴 아님, 문서 기준): `.gemini/settings.json`에 `{"context": {"fileName": ["AGENTS.md"]}}`를 설정해야 `AGENTS.md`를 읽는다. 개인 구글 계정으로는 Gemini CLI를 쓸 수 없어 Antigravity CLI를 권장한다.
- **개인 설정**은 `CLAUDE.local.md` 등 각 툴의 로컬 파일에 두고 커밋하지 않는다.

### 확인 필요

- Windows 동작 (macOS에서만 확인, 1-5에서 HGM_workspace 연결 시 확인)
- 기존 `frontend/CLAUDE.md`는 rules/frontend 이관(4-1a) 후 `--force`로 생성 파일로 교체
