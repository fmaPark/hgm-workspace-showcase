# 평가 데이터셋 (3-3 → 4-4)

과거 PR에 Codex 리뷰를 다시 돌려 사람 리뷰 지적 사항(정답)과 비교하기 위한 데이터셋이다.
원본은 과거 PR 평가 데이터셋 시트(3-2)이고, 이 폴더에서 정제한다.

| 파일 | 내용 |
|---|---|
| `raw/{FE,BE,QA}.csv` | 시트 역할 탭을 CSV로 내려받은 원본 |
| `exclusions.json` | 평가에서 뺀 PR과 사유. 키는 `역할-PR번호` |
| `annotations.json` | 시트에 없는 판정 정보: 정답별 탐지 난이도, 정답 외 지적과 판정. 키는 `역할-PR번호` |
| `build.js` | 정제 스크립트 |
| `dataset.jsonl` | 4-4 입력. PR 하나당 한 줄 (생성 파일) |
| `summary.md` | 구성·난이도·토큰 수·정답 외 지적·제외·보정 내역 (생성 파일) |
| `run/make_snapshot_prs.js` | 4-4 실행: 평가셋 PR을 테스트 저장소에 스냅샷 PR로 재현 |
| `run/collect_reviews.js` | 4-4 실행: 스냅샷 PR의 리뷰 봇 코멘트 수집 |
| `results/` | 4-4 실행 회차별 PR 번호 매핑과 리뷰 원문, 판정 결과 |

## 갱신 방법

```bash
cd eval
npm install
node build.js
```

시트가 바뀌면 해당 역할 탭을 `파일 > 다운로드 > CSV`로 받아 `raw/`에 덮어쓰고 다시 실행한다. gh CLI 로그인이 필요하다.
새 PR이 들어오면 `annotations.json`의 `detectability`에 그 PR 정답의 근거 링크(시트 "근거 링크" 열)별로 난이도를 적어야 스크립트가 통과한다. 시트에서 행 순서가 바뀌어도 라벨이 어긋나지 않게 행 순서가 아닌 근거 링크로 연결한다.

## 4-4 실행 (Codex 리뷰 재현)

평가셋 PR을 그대로 `@codex review` 하면 이후의 수정 커밋이 보여 공정한 평가가 안 된다. 그래서 테스트 저장소에 PR마다 base·head 스냅샷을 히스토리 없이 올려 PR을 다시 만든다.

1. 준비: private 테스트 저장소를 만들고 Actions를 끈다. Codex를 그 저장소에 연결하고 Code review를 켠다. hgm-workspace를 `git clone --bare`로 받아 둔다.
2. 스냅샷 PR 생성: `node eval/run/make_snapshot_prs.js --dataset eval/dataset.jsonl --git-dir <bare 디렉터리> --agents <리뷰에 쓸 AGENTS.md> --target <owner/repo> --out eval/results/<날짜>-runN-pr-map.json`
   - 재정제 코드로 돌릴 때는 `--overlay <재정제 JSON> --prefix FE2`를 더한다.
   - org 코드를 개인 저장소로 올리는 단계라, 저장소는 반드시 private으로 두고 평가 후 삭제한다.
3. PR마다 `@codex review`를 단다.
4. 리뷰가 끝나면 수집: `node eval/run/collect_reviews.js --repo <owner/repo> --map <pr-map.json> --out eval/results/<날짜>-runN-reviews.json`
5. 아래 판정 기준으로 판정하고 `results/README.md`에 회차별로 정리한다. 정답 외 지적은 `annotations.json`의 `additional_findings`에 넣는다.

## 판정 기준

리뷰 봇 지적 하나를 정답과 비교해 넷 중 하나로 판정한다.

| 판정 | 기준 |
|---|---|
| 적중 | 정답과 같은 파일이고, 같은 근본 원인(왜 결함인지)을 짚었다. 줄 번호는 ±10줄 안이면 같다고 본다 |
| 부분 적중 | 같은 근본 원인을 짚었지만 발생 조건이나 위치가 다르다 (예: 같은 `step-${id}` 변환 결함을 다른 입력 경로로 지적) |
| 놓침 | 정답에 대응하는 지적이 없다 |
| 정답 외 지적 | 정답 어디에도 대응하지 않는 지적. 바로 오탐으로 세지 않고 아래 절차로 판정한다 |

- 정답 하나에 지적 여러 개가 대응하면 가장 가까운 하나만 적중으로 세고 나머지는 정답 외 지적으로 둔다.
- 문제없음 PR에 달린 지적은 모두 정답 외 지적이다.

## 정제 규칙

- **base·head 커밋**: 리뷰 지적 PR은 시트의 기준 커밋(첫 리뷰 시점)을 head로, 문제없음·머지 후 버그 PR은 PR 마지막 커밋을 head로 쓴다. base는 PR base 브랜치와의 merge-base다. 시트에 머지 커밋이 적혀 있으면 PR 마지막 커밋으로 바로잡고 `summary.md`에 남긴다.
- **변경 줄 수**: GitHub 값으로 다시 확인한다.
- **지적 위치**: `파일:라인`은 `{path, line}`, 그 외는 `{path, detail}`로 나눈다. 지적 위치의 파일이 base…head diff에 없으면 스크립트가 실패한다.
- **토큰 수**: `o200k_base`(js-tiktoken)로 base…head diff만 센다. Codex는 저장소 맥락을 함께 읽으므로 실제 입력은 이보다 크다. 락파일(`package-lock.json` 등)을 뺀 값도 함께 남긴다.
- **제외**: 정답이 확정되지 않았거나, 리뷰에서 잡아야 할 결함이 아닌 PR은 `exclusions.json`에 사유와 함께 둔다.

## 탐지 난이도 (`detectability`)

정답 지적마다 diff만 보고 찾을 수 있는 문제인지 나눈다. 결과는 난이도별로 따로 집계한다.

| 값 | 기준 | 예 |
|---|---|---|
| `diff 내` | 바뀐 코드만 읽어도 결함이 드러남 | 식별자를 Number로 변환해 정밀도 손실 |
| `맥락 필요` | 바뀌지 않은 코드나 다른 흐름을 알아야 함 | 라우트별 권한 구조, revert로 사라진 동작 |
| `운영 조건 필요` | 데이터 규모·외부 API 한도 같은 운영 상황이 있어야 드러남 | 대량 조직 변경 시 Plane API 429 증폭 |

## 정답 외 지적 판정

Codex가 정답에 없는 지적을 하면 바로 오탐으로 세지 않는다. 사람 리뷰가 놓친 실제 결함일 수 있기 때문이다.

1. 4-4 실행 결과에서 정답과 매칭되지 않은 지적을 `annotations.json`의 `additional_findings`에 `verdict: "미판정"`으로 넣는다.
2. 해당 파트 담당이 코드를 확인해 `유효` 또는 `오탐`으로 바꾸고 `judged_by`, `note`를 채운다.
3. `유효`는 탐지 성공으로, `오탐`은 오탐으로 집계한다. `미판정`이 남아 있으면 결과 보고에 그 수를 함께 적는다.

## 결과 보고 방법

- 표본이 작아(PR 8건, 정답 8개) 1건 차이로 비율이 크게 흔들린다. 비율보다 "정답 8개 중 n개"처럼 **건수로 보고**한다.
- 같은 PR을 2회 이상 실행해 결과 차이를 함께 적는다.
- 탐지율은 난이도별로 나눠 보고한다. `diff 내` 문제를 놓친 것과 `운영 조건 필요` 문제를 놓친 것은 의미가 다르다.

## dataset.jsonl 필드

| 필드 | 설명 |
|---|---|
| `id` | `역할-PR번호` |
| `kind` | 리뷰 지적 / 문제없음 / 머지 후 버그 |
| `base_sha`, `head_sha` | 리뷰 대상 diff 범위. 테스트 레포 재현 시 base에서 브랜치를 만들고 head까지 cherry-pick 또는 checkout |
| `changed_lines`, `large`, `files` | 변경 규모. `large`는 850줄 초과 |
| `tokens` | diff 토큰 수 |
| `expected_findings[]` | 정답. `summary`, `location`, `category`, `severity`, `evidence`, `detectability` |
| `additional_findings[]` | 정답 외 지적. `summary`, `location`, `source`(실행 회차), `verdict`(유효 / 오탐 / 미판정), `judged_by`, `note` |
| `notes[]` | 시트 비고와 정제 중 보정 내역 |
