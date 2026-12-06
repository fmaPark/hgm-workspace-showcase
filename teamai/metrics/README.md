# metrics

성공 지표 측정 스크립트와 결과. 지표 정의는 성공 지표 정의서를 따른다.

| 파일 | 지표 | 태스크 |
|---|---|---|
| `first_review_time.js` | 첫 리뷰 소요 시간 (정의서 2.1) | 3-4, 6-3 |
| `baseline-2026-10.md` | 도입 전 베이스라인 결과 | 3-4 |
| `review_bot_feedback.js` | 리뷰 봇 코멘트 채택률·오탐률 (정의서 2.2·2.3), 리뷰 미게시 PR | 5-2, 6-3 |

## 실행

Node.js 18 이상, `gh` CLI 로그인(hgm-workspace 읽기 권한) 필요. 외부 패키지 없음.

```bash
node metrics/first_review_time.js --from 2026-09-18 --to 2026-10-18
node metrics/first_review_time.js --from 2026-11-23 --to 2026-11-30 --grace 7 --json shadow.json  # PR별 상세 저장
```

- `--grace N`: 기간 끝 이후 N일까지 달린 리뷰도 첫 리뷰로 인정한다. 기간이 끝난 직후 재면 막바지 PR이 리뷰를 받을 시간이 없어 "리뷰 없는 PR"로 잡히므로, **Shadow처럼 짧은 기간은 `--grace 7`로 기간 종료 7일 뒤에 잰다.** 관찰 종료 시점이 아직 지나지 않았으면 경고를 내고 `observationComplete: false`로 표시한다.
- 베이스라인(9/18~10/18)은 `--grace 7`로 재도 결과가 같다(11/19 확인). 측정을 기간 종료 한참 뒤에 했기 때문이다.

- 날짜는 KST 기준이며, `--from` 00:00:00부터 `--to` 23:59:59까지 생성된 PR을 측정한다.
- 측정 대상: Base 브랜치가 master 또는 통합 브랜치(`feature/<분류>/base`)인 PR. GitHub Flow 전환 전 기간을 잴 때를 위해 develop·release도 포함한다
- 제외: 동기화·배포 PR(head가 master·develop·release인 merge-down, `sync/*`, 통합 브랜치 → master PR), 봇 PR, 측정 종료 시점까지 머지 없이 닫힌 PR. 통합 브랜치 → master PR은 하위 PR에서 이미 리뷰된 묶음이라 하위 PR을 대신 잰다
- 시작 시점: Ready for review 시각(Draft로 생성됐으면 전환 시각)과 첫 리뷰어 지정 시각 중 늦은 시각. 리뷰어 지정이 없거나, 리뷰어 지정 전에 리뷰가 먼저 달렸으면 Ready for review 시각
- 첫 리뷰: 작성자·봇이 아닌 사람이 시작 시점 이후 제출한 리뷰(Comment, Approve, Request changes, 라인 코멘트 포함) 중 가장 이른 것
- 측정 종료 시점까지 첫 리뷰가 없으면 시간 통계에서 빼고 "리뷰 없는 PR"로 따로 센다.

## 리뷰 봇 코멘트 집계 (`review_bot_feedback.js`)

```bash
node metrics/review_bot_feedback.js --from 2026-11-23 --to 2026-11-30
node metrics/review_bot_feedback.js --from 2026-11-23 --to 2026-11-30 --json feedback.json  # 지적별 상세 저장
node metrics/review_bot_feedback.js --from 2026-11-23 --to 2026-11-30 --scope all          # BE 평가 검증 후 전체 범위
```

- 측정 대상 PR과 제외 기준은 `first_review_time.js`와 같다. 통합 브랜치(`feature/<분류>/base`)로 가는 하위 PR은 집계하고, 통합 브랜치에서 master로 올리는 PR은 Code Review Rules와 같게 제외한다. 이 기준은 `lib/pr-filters.js` 한 곳에서 두 스크립트가 같이 쓴다.
- Shadow 운영 중에는 Code Review Rules 임시 규칙에 맞춰 `frontend/`만 집계한다(`--scope` 기본값).
  - 변경 파일이 모두 `frontend/` 밖인 PR은 측정 대상에서 빼고, 리뷰 미게시 목록에도 넣지 않는다.
  - `frontend/` 밖 파일에 달린 봇 지적은 "범위 위반"(`outOfScope`)으로 따로 세고 채택률·오탐률 분모에서 뺀다.
- Codex 봇(`chatgpt-codex-connector`)이 코드 줄에 단 지적 1건을 판정 단위로 하고, PR 작성자의 리액션으로 1차 분류한다.
  - 👍 → 채택
  - 👎 → 오탐 후보. 답글에 "유효하지만 반영하지 않음"이 있으면 미채택
  - 리액션 없음 → 판정 필요 (담당자가 후속 커밋으로 확인)
- 판정 필요 항목은 분모에서 빼고 채택률·오탐률을 낸다. 오탐률은 후보 기준이라 최종 판정 전에는 상한값이다. 판정된 지적의 비율(`decidedRatio`)을 함께 보고 표본이 충분한지 판단한다.
- 전체와 P0·P1별로 집계하고, 코드 문제가 아닌 안내 코멘트 건수와 리뷰가 게시되지 않은 Open PR 목록(`openPrsWithoutReview`)을 함께 출력한다. Codex가 자동으로 다는 상태·접수 코멘트는 안내 코멘트에서 빼고 `statusComments`로 따로 센다. 리뷰 게시 여부는 실제 리뷰 제출이나 상태 `completed`로 판단한다.
- 코멘트 하나에 지적이 여러 개면 하나로 센다. 이런 코멘트는 담당자가 나눠서 판정한다.
- `--bot <login>`으로 집계할 봇 계정을 바꿀 수 있다.
