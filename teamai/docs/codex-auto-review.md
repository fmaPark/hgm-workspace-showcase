# Codex 자동 리뷰 설정안

## 현재 상태
- 자동 리뷰는 꺼져 있고, `@codex review` 코멘트로만 수동 실행한다 (5-1 결정).
- 결제·연동 계정은 팀 대표 계정(Plus)이다. 자동 리뷰 설정 변경도 이 계정에서 한다.

## Shadow 가동(6-2) 때 켜는 방법
- Codex 설정의 Code review에서 hgm-workspace 레포의 자동 리뷰를 켠다. 자동 리뷰 설정에는 레포 push/admin 권한이 필요하다 (1-6c).
- 리뷰 대상 판별은 두 단계로 나뉜다.
  - Codex 설정: 어떤 PR 이벤트에서 리뷰할지 (Draft 제외 등)
  - Code Review Rules(AGENTS.md): 동기화·배포 PR, 봇 PR, lock·자동 생성·바이너리 파일은 지적하지 않음 (4-5)
- 끄는 방법도 같은 설정에서 한다. 오탐이 많거나 사용량이 한도에 가까우면 끄고 수동 실행으로 돌아간다.

## 운영 (기능정의서 REV-06)
- 운영자는 매일 1회 리뷰가 게시되지 않은 PR을 확인한다. `node metrics/review_bot_feedback.js --from <시작일> --to <오늘>`의 `openPrsWithoutReview`가 그 목록이다.
- 리뷰가 없는 PR에는 `@codex review`로 한 번 재요청하고, 다음 확인 때도 없으면 리뷰 미게시 PR로 기록한다.
- Plus의 Code Review 사용량은 별도로 집계되고 한도를 넘으면 크레딧을 추가로 사야 한다 (1-6c). Shadow 첫 주에 사용량을 확인한다.

## 연동 후 테스트로 확인할 것
- 자동 리뷰 트리거: PR 생성, Draft → Ready 전환, 신규 커밋 추가 때 각각 리뷰가 실행되는지 (EXP-01)
- Draft PR이 제외되는지 (EXP-02)
- ~~결제 계정이 아닌 팀원이 단 `@codex review`에도 리뷰가 실행되는지~~ → 확인함 (2026-11-20, 평가용 테스트 저장소). ChatGPT 플랜이 없는 계정이 단 `@codex review`에도 리뷰가 게시됐다.
