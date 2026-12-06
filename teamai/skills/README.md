# skills

SKILL.md 단위 스킬. 스킬 하나당 폴더 하나(`skills/<스킬 이름>/SKILL.md`)로 둔다.
sync 스크립트가 HGM_workspace의 `.agents/skills/`(Codex, Antigravity)와 `.claude/skills/`(Claude Code)로 생성한다.

스킬은 [`_TEMPLATE.md`](_TEMPLATE.md) 형식으로 작성한다. 요약하면 frontmatter(`name`, `description`)와 목적·절차·Red Flags·검증 기준으로 구성한다.

`SKILL.md`가 있는 폴더만 sync 대상이다. 이 README와 `_TEMPLATE.md`는 생성되지 않는다.

## 공통 스킬

| 스킬 | 하는 일 | 근거 |
|---|---|---|
| [`bug-report`](bug-report/SKILL.md) | 버그 원인을 분석하고 버그 이슈 양식으로 이슈 초안 작성 | 팀 AI 서베이에서 10명 중 8명이 오류 원인 분석·버그 수정에 AI를 사용 |
| [`pr-description`](pr-description/SKILL.md) | 변경 내용을 바탕으로 PR 템플릿에 맞춘 PR 제목·본문 작성 | 서베이에서 PR 메시지가 템플릿을 따르지 않는 문제와 요구사항 확인 부담이 언급됨 |
