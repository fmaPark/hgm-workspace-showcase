# rules

파트별 규칙. 각 폴더의 `.md` 파일을 sync 스크립트가 HGM_workspace의 `AGENTS.md`(common, backend, security, qa) 또는 `frontend/AGENTS.md`(frontend)로 합쳐 생성한다.

규칙은 [`_TEMPLATE.md`](_TEMPLATE.md) 형식으로 작성한다. 요약하면 규칙마다 ID·규칙 한 문장·이유·범위·수준(필수/권장)·Bad/Good 예시를 둔다.

| 폴더 | 담당 | 예산 | 태스크 |
|---|---|---|---|
| `common/` | 공통 담당 | 4KB | 1-3 |
| `frontend/` | FE 담당 | 10KB | 4-1a |
| `backend/` | BE 담당 | 6KB | 4-1b |
| `security/` | 보안 담당 | 3KB | 4-1b |
| `qa/` | QA 담당 | 3KB | 4-1c |

각 폴더의 `README.md`, `.gitkeep`과 `rules/` 바로 아래 파일(`README.md`, `_TEMPLATE.md`)은 sync 대상에서 제외한다.

`common/`은 AGENTS.md 코어에 담기 어려운 공통 규칙이 생길 때 사용한다.
