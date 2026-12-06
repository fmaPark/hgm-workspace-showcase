#!/usr/bin/env bash
# .github/scripts의 QA 스크립트 시나리오 테스트. 임시 git 저장소와 gh 스텁으로 실행한다.
# 스텁은 응답을 JSON으로 만들어 스크립트의 jq 식을 실제 jq로 적용한다(jq 필요).
# 실행: bash .github/scripts/tests/qa-scripts.test.sh
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EXEMPT_SRC="$(cd "$SRC_DIR/../.." && pwd)/.github/qa-exempt-paths.txt"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

export REPO="org/repo" PR="1" BASE_REF="master" MERGEABLE_RETRY_SECONDS=0
export GH_STATE="$WORK/gh"
mkdir -p "$WORK/bin"

# GitHub 상태: labels/<PR>, labels_snapshot/<PR>(다음 라벨 조회 1회만 이 값), events/<PR>(qa:deploy 부착 시각),
# statuses/<SHA>(success인 context), heads/<PR>, state/<PR>, mergeable/<PR>, comments/<PR>,
# runs_pending·runs_queued(대기 run의 PR 번호), run_started_at, GH_FAIL(경로에 이 문자열이 있으면 API 실패),
# listed_but_removed(열린 PR 목록에는 qa:deploy가 있지만 조회 직후 다른 run이 지운 PR 번호)
cat > "$WORK/bin/gh" <<'STUB'
#!/usr/bin/env bash
set -euo pipefail
[ "$1" = "api" ] || exit 2
shift
method=GET path="" fields=() expr="."
while [ $# -gt 0 ]; do
  case "$1" in
    -X) method="$2"; shift 2 ;;
    -f) fields+=("$2"); shift 2 ;;
    --jq) expr="$2"; shift 2 ;;
    --paginate) shift ;;
    *) path="$1"; shift ;;
  esac
done
if [ -n "${GH_FAIL:-}" ] && [[ "$path" == *"$GH_FAIL"* ]]; then
  echo "gh: Server Error (HTTP 502)" >&2
  exit 1
fi
field() { local f; for f in "${fields[@]}"; do [[ $f == "$1="* ]] && echo "${f#*=}"; done; return 0; }
lines_json() { jq -R 'select(length > 0)' | jq -s '.'; }
num="${path#*/issues/}"; num="${num%%/*}"
labels="$GH_STATE/labels/$num"
case "$method $path" in
  "GET repos/"*"/issues/"*"/labels?per_page=100")
    if [ -f "$GH_STATE/labels_snapshot/$num" ]; then
      cat "$GH_STATE/labels_snapshot/$num"; rm "$GH_STATE/labels_snapshot/$num"
    else
      cat "$labels" 2>/dev/null || true
    fi ;;
  "GET repos/"*"/issues/"*"/events?per_page=100")
    (cat "$GH_STATE/events/$num" 2>/dev/null || true) | lines_json \
      | jq '[.[] | {event: "labeled", label: {name: "qa:deploy"}, created_at: .}]' | jq -r "$expr" ;;
  "POST repos/"*"/issues/"*"/labels")
    name="$(field 'labels[]')"
    grep -Fxqs "$name" "$labels" || echo "$name" >> "$labels" ;;
  "DELETE repos/"*"/issues/"*"/labels/"*)
    name="${path##*/}"; name="${name//%3A/:}"
    if ! grep -Fxqs "$name" "$labels"; then
      echo "gh: Label does not exist (HTTP 404)" >&2
      exit 1
    fi
    grep -Fxv "$name" "$labels" > "$labels.tmp" || true
    mv "$labels.tmp" "$labels" ;;
  "POST repos/"*"/issues/"*"/comments") field body >> "$GH_STATE/comments/$num" ;;
  "GET repos/"*"/pulls?state=open&per_page=100")
    for n in $(cat "$GH_STATE/listed_but_removed" 2>/dev/null); do
      jq -n --argjson number "$n" '{number: $number, labels: [{name: "qa:deploy"}]}'
    done
    for f in "$GH_STATE/labels/"*; do
      [ -f "$f" ] || continue
      jq -n --argjson number "$(basename "$f")" --argjson labels "$(lines_json < "$f")" \
        '{number: $number, labels: [$labels[] | {name: .}]}'
    done | jq -s '.' | jq -r "$expr" ;;
  "GET repos/"*"/pulls/"*)
    n="${path##*/pulls/}"
    jq -n --arg state "$(cat "$GH_STATE/state/$n" 2>/dev/null || echo open)" \
      --arg sha "$(cat "$GH_STATE/heads/$n" 2>/dev/null || cat "$GH_STATE/head")" \
      --argjson mergeable "$(cat "$GH_STATE/mergeable/$n" 2>/dev/null || echo true)" \
      --argjson labels "$( (cat "$GH_STATE/labels/$n" 2>/dev/null || true) | lines_json)" \
      '{state: $state, head: {sha: $sha}, mergeable: $mergeable, labels: [$labels[] | {name: .}]}' \
      | jq -r "$expr" ;;
  "GET repos/"*"/commits/"*"/status")
    sha="${path#*/commits/}"; sha="${sha%/status}"
    (cat "$GH_STATE/statuses/$sha" 2>/dev/null || true) | lines_json \
      | jq '{statuses: [.[] | {context: ., state: "success"}]}' | jq -r "$expr" ;;
  "POST repos/"*"/statuses/"*) field context >> "$GH_STATE/statuses/${path##*/}" ;;
  "GET repos/"*"/actions/runs/"*)
    jq -n --arg started "$(cat "$GH_STATE/run_started_at")" '{workflow_id: 7, run_started_at: $started}' \
      | jq -r "$expr" ;;
  "GET repos/"*"/actions/workflows/7/runs?event=pull_request&per_page=100&status="*)
    (cat "$GH_STATE/runs_${path##*status=}" 2>/dev/null || true) | lines_json \
      | jq '{workflow_runs: [.[] | {pull_requests: [{number: tonumber}]}]}' | jq -r "$expr" ;;
  *) echo "unexpected gh call: $method $path" >&2; exit 2 ;;
esac
STUB
chmod +x "$WORK/bin/gh"
export PATH="$WORK/bin:$PATH"

export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
git init -q --bare -b master "$WORK/origin.git"
git -C "$WORK/origin.git" config uploadpack.allowAnySHA1InWant true
git clone -q "$WORK/origin.git" "$WORK/dev" 2>/dev/null
cd "$WORK/dev"
mkdir -p .github/scripts app docs frontend/docs
cp "$SRC_DIR"/*.sh .github/scripts/
cp "$EXEMPT_SRC" .github/qa-exempt-paths.txt
echo v1 > app/main.py
echo v1 > docs/guide.md
git add -A && git commit -qm base && git push -q origin master

git clone -q "$WORK/origin.git" "$WORK/runner"
# Actions 러너와 같은 git 기본값(비ASCII 경로 이스케이프)을 쓴다.
git -C "$WORK/runner" config core.quotePath true

commit() { # 파일 내용 바꾸고 커밋, sha 출력
  echo "$2" > "$1" && git add -A && git commit -qm "$2" && git rev-parse HEAD
}

merge_master() { # master에 문서 커밋을 추가하고 PR 브랜치로 충돌 없이 merge, sha 출력
  local branch
  branch="$(git rev-parse --abbrev-ref HEAD)"
  git checkout -q master && commit docs/guide.md "$1" > /dev/null && git push -q origin master
  git checkout -q "$branch" && git merge -q --no-edit master && git rev-parse HEAD
}

reset_pr() { # 새 PR 브랜치와 GitHub 상태 초기화
  git checkout -q master && git pull -q origin master
  git checkout -q -B "pr-$1" master
  rm -rf "$GH_STATE"
  mkdir -p "$GH_STATE"/{labels,labels_snapshot,events,statuses,heads,state,mergeable,comments}
}

set_head() { echo "$1" > "$GH_STATE/head"; git push -q -f origin "HEAD:refs/heads/pr" 2>/dev/null; }

labels_run() { # ACTION HEAD_SHA [LABEL] [EVENT_TIME]
  (cd "$WORK/runner" && git fetch -q origin && git fetch -q origin "$2" \
    && ACTION="$1" HEAD_SHA="$2" LABEL="${3:-}" EVENT_TIME="${4:-}" \
      bash .github/scripts/qa-labels.sh > /dev/null 2>&1)
}

gate_run() { # HEAD_SHA → 0 통과, 1 실패
  (cd "$WORK/runner" && git fetch -q origin "$1" && HEAD_SHA="$1" bash .github/scripts/qa-gate.sh > /dev/null 2>&1)
}

release_run() { # CURRENT_PR RUN_STARTED_AT [대기 run PR 번호...] — 이번 attempt에서 배포한 경우
  echo "$2" > "$GH_STATE/run_started_at"
  printf '%s\n' "${@:3}" > "$GH_STATE/runs_pending"
  (cd "$WORK/runner" && CURRENT_PR="$1" HEAD_SHA="sha-$1" GITHUB_RUN_ID=100 \
    DEPLOY_ATTEMPT="${DEPLOY_ATTEMPT:-1}" GITHUB_RUN_ATTEMPT="${GITHUB_RUN_ATTEMPT:-1}" \
    bash .github/scripts/release-qa-deploy.sh > /dev/null 2>&1)
}

request_valid() { # PR HEAD_SHA → valid=true면 0
  local out="$WORK/request-output"
  : > "$out"
  (cd "$WORK/runner" && PR="$1" HEAD_SHA="$2" GITHUB_OUTPUT="$out" \
    bash .github/scripts/qa-deploy-request-valid.sh > /dev/null)
  grep -Fxq valid=true "$out"
}

label() { echo "$1" >> "$GH_STATE/labels/${2:-$PR}"; }
has() { grep -Fxqs "$1" "$GH_STATE/labels/${2:-$PR}"; }
label_deploy() { # TIME [PR] — qa:deploy 부착과 부착 이벤트 기록
  label qa:deploy "${2:-$PR}"
  echo "$1" >> "$GH_STATE/events/${2:-$PR}"
}
deployed() { echo qa/deployed >> "$GH_STATE/statuses/$1"; }
has_status() { grep -Fxqs "$2" "$GH_STATE/statuses/$1"; }
approve() { # SHA — 배포된 커밋에 QA가 qa:passed를 붙임
  deployed "$1"; label qa:passed; labels_run labeled "$1" qa:passed
}
commented() { [ -s "$GH_STATE/comments/${1:-$PR}" ]; }

pass=0 fail=0
check() { # 설명 명령...
  local desc="$1"; shift
  if "$@"; then pass=$((pass + 1)); echo "ok   $desc"; else fail=$((fail + 1)); echo "FAIL $desc"; fi
}
not() { ! "$@"; }

# 1. 문서만 바꾼 PR
reset_pr docs
D=$(commit docs/guide.md d1); set_head "$D"
labels_run opened "$D"
check "문서 PR: qa:none 부착" has qa:none
check "문서 PR: Gate 통과" gate_run "$D"

# 2. 연속 push: 문서 커밋 직후 코드 커밋, 이전 커밋 run이 늦게 끝남
reset_pr race
D=$(commit docs/guide.md d2); set_head "$D"
labels_run opened "$D"
C=$(commit app/main.py c2); set_head "$C"
labels_run synchronize "$C"
labels_run synchronize "$D"
check "연속 push: 이전 커밋 run이 늦게 끝나도 qa:none 없음" not has qa:none
check "연속 push: 최신 코드 커밋 Gate 실패" not gate_run "$C"
label qa:none
check "연속 push: qa:none이 남아 있어도 코드 커밋 Gate 실패" not gate_run "$C"

# 3. 이전 커밋 run이 최신 커밋의 승인 라벨을 지우지 않음
reset_pr stale-remove
A=$(commit app/main.py a3); set_head "$A"
B=$(commit app/main.py b3); set_head "$B"
approve "$B"
labels_run synchronize "$A"
check "늦게 끝난 이전 run: 최신 커밋의 qa:passed 유지" has qa:passed
check "늦게 끝난 이전 run: 최신 커밋 Gate 통과" gate_run "$B"

# 4. qa:passed 후 일반 커밋 push
reset_pr push
A=$(commit app/main.py a4); set_head "$A"
approve "$A"
check "승인 커밋 Gate 통과" gate_run "$A"
B=$(commit app/main.py b4); set_head "$B"
labels_run synchronize "$B"
check "일반 커밋 push: qa:passed 해제" not has qa:passed
label qa:passed
check "일반 커밋 push: 라벨만 다시 붙여도 승인 없는 커밋 Gate 실패" not gate_run "$B"

# 5. 충돌 없는 master merge-down
reset_pr merge
A=$(commit app/main.py a5); set_head "$A"
approve "$A"
M=$(merge_master m5); set_head "$M"
labels_run synchronize "$M"
check "clean merge-down: qa:passed 유지" has qa:passed
check "clean merge-down: Gate 통과" gate_run "$M"

# 6. 승인 안 된 커밋 위의 merge-down은 승인을 이어받지 않음
reset_pr chain
A=$(commit app/main.py a6); set_head "$A"
approve "$A"
B=$(commit app/main.py b6); set_head "$B"
M=$(merge_master m6); set_head "$M"
labels_run synchronize "$M"
check "미승인 커밋의 merge-down: qa:passed 해제" not has qa:passed
check "미승인 커밋의 merge-down: Gate 실패" not gate_run "$M"

# 7. evil merge
reset_pr evil
A=$(commit app/main.py a7); set_head "$A"
approve "$A"
git checkout -q master && commit docs/guide.md m7 > /dev/null && git push -q origin master
git checkout -q pr-evil && git merge -q --no-commit master > /dev/null 2>&1 && echo evil > app/main.py && git add -A \
  && git commit -qm evil && M=$(git rev-parse HEAD); set_head "$M"
labels_run synchronize "$M"
check "evil merge: qa:passed 해제" not has qa:passed

# 8. 재오픈
reset_pr reopen
A=$(commit app/main.py a8); set_head "$A"
label_deploy 2026-11-17T00:00:00Z; approve "$A"
labels_run reopened "$A" "" 2026-11-17T01:00:00Z
check "재오픈(head 그대로): qa:passed 유지" has qa:passed
check "재오픈(head 그대로): Gate 통과" gate_run "$A"
check "재오픈: qa:deploy 해제" not has qa:deploy
B=$(commit app/main.py b8); set_head "$B"
labels_run reopened "$B"
check "닫힌 동안 push 후 재오픈: qa:passed 해제" not has qa:passed
label qa:passed
check "닫힌 동안 push 후 재오픈: Gate 실패" not gate_run "$B"

# 9. qa:deploy·qa:skip
reset_pr deploy
A=$(commit app/main.py a9); set_head "$A"
label_deploy 2026-11-17T00:00:00Z; labels_run labeled "$A" qa:deploy
check "labeled 이벤트: qa:deploy 유지" has qa:deploy
B=$(commit app/main.py b9); set_head "$B"
labels_run synchronize "$B" "" 2026-11-17T01:00:00Z
check "새 push: qa:deploy 해제" not has qa:deploy
check "라벨 없는 코드 PR Gate 실패" not gate_run "$B"
label qa:skip
check "qa:skip Gate 통과" gate_run "$B"

# 10. 승인 후 같은 커밋의 synchronize run 재실행, 승인이 synchronize run보다 먼저 처리
reset_pr rerun
A=$(commit app/main.py a10); set_head "$A"
B=$(commit app/main.py b10); set_head "$B"
labels_run synchronize "$B" "" 2026-11-17T01:00:00Z
approve "$B"
labels_run synchronize "$B" "" 2026-11-17T01:00:00Z
check "재실행: 현재 커밋 승인 유지" has qa:passed
check "재실행: Gate 통과" gate_run "$B"
label_deploy 2026-11-17T02:00:00Z; labels_run labeled "$B" qa:deploy
labels_run synchronize "$B" "" 2026-11-17T01:00:00Z
check "재실행: push 이후에 붙은 qa:deploy 유지" has qa:deploy
C=$(commit app/main.py c10); set_head "$C"
approve "$C"
labels_run synchronize "$C" "" 2026-11-17T03:00:00Z
check "승인이 synchronize run보다 먼저 처리: qa:passed 유지" has qa:passed
check "승인이 synchronize run보다 먼저 처리: push 이전 qa:deploy 해제" not has qa:deploy

# 11. 한글 파일명 문서만 바꾼 PR
reset_pr korean
K=$(commit "frontend/docs/요구사항정의서(RFP)_v1.0.1.md" k11); set_head "$K"
labels_run opened "$K"
check "한글 파일명 문서 PR: qa:none 부착" has qa:none
check "한글 파일명 문서 PR: Gate 통과" gate_run "$K"

# 12. 배포 후 다른 PR의 qa:deploy 해제: #2 직전 배포, #1 이번 배포(02:00 시작), #3 #1 배포 중 요청(대기 run)
reset_pr release
label_deploy 2026-11-17T01:00:00Z 2
label_deploy 2026-11-17T02:00:00Z 1
label_deploy 2026-11-17T02:05:00Z 3
release_run 1 2026-11-17T02:00:00Z 3
check "배포 후: 배포된 커밋에 qa/deployed 기록" has_status sha-1 qa/deployed
check "배포 후: 직전에 배포된 PR의 qa:deploy 해제" not has qa:deploy 2
check "배포 후: 이번 배포 PR의 qa:deploy 유지" has qa:deploy 1
check "배포 후: 대기 run이 있는 PR의 qa:deploy 유지" has qa:deploy 3
release_run 3 2026-11-17T02:30:00Z
check "대기 PR 배포 후: 앞 PR의 qa:deploy 해제" not has qa:deploy 1
check "대기 PR 배포 후: 대기 PR의 qa:deploy 유지" has qa:deploy 3

# 13. 같은 초에 들어온 요청
reset_pr same-second
label_deploy 2026-11-17T02:00:00Z 1
label_deploy 2026-11-17T02:00:00Z 2
release_run 1 2026-11-17T02:00:00Z 2
check "같은 초 요청: 대기 중인 PR의 qa:deploy 유지" has qa:deploy 2
release_run 2 2026-11-17T02:10:00Z
check "같은 초 요청: 대기 PR 배포 후 앞 PR 해제" not has qa:deploy 1

# 14. 대기 run이 뒤 요청에 밀려 취소된 PR, run 생성 직전에 붙은 라벨
reset_pr cancelled
label_deploy 2026-11-17T01:00:00Z 1
label_deploy 2026-11-17T01:01:00Z 2
label_deploy 2026-11-17T01:02:00Z 3
release_run 1 2026-11-17T01:00:00Z 3
check "대기 run이 취소된 PR: 이번 run 시작 뒤 요청이라 유지" has qa:deploy 2
release_run 3 2026-11-17T01:20:00Z
check "다음 배포 후: 대기 run이 취소된 PR 해제" not has qa:deploy 2
label_deploy 2026-11-17T01:30:00Z 2
release_run 3 2026-11-17T01:20:00Z
check "run 생성 전이라 대기 목록에 없는 새 요청: 유지" has qa:deploy 2

# 15. 배포 직전 요청 유효성
reset_pr request
A=$(commit app/main.py a15); set_head "$A"; echo "$A" > "$GH_STATE/heads/1"
label_deploy 2026-11-17T01:00:00Z 1
check "유효한 요청: 배포" request_valid 1 "$A"
B=$(commit app/main.py b15); echo "$B" > "$GH_STATE/heads/1"
check "head가 바뀐 요청: 배포 안 함" not request_valid 1 "$A"
echo "$A" > "$GH_STATE/heads/1"; echo closed > "$GH_STATE/state/1"
check "닫힌 PR 요청: 배포 안 함" not request_valid 1 "$A"

# 16. A 배포 실패 → B 배포 성공 → A의 실패 run 재시도
reset_pr retry
A=$(commit app/main.py a16); echo "$A" > "$GH_STATE/heads/1"; echo "$A" > "$GH_STATE/heads/2"
label_deploy 2026-11-17T01:00:00Z 1
label_deploy 2026-11-17T01:05:00Z 2
check "B 배포: 요청 유효" request_valid 2 "$A"
release_run 2 2026-11-17T01:05:00Z
check "B 배포 후: 실패한 A의 qa:deploy 해제" not has qa:deploy 1
check "A 재시도: 해제된 요청이라 배포 안 함" not request_valid 1 "$A"
check "A 재시도 후: 스테이징에 있는 B의 qa:deploy 유지" has qa:deploy 2

# 17. 배포 job은 이전 attempt 결과를 재사용하고 정리 job만 재실행(Re-run failed jobs)
reset_pr rerun-release
label_deploy 2026-11-17T01:00:00Z 1
label_deploy 2026-11-17T01:05:00Z 2
DEPLOY_ATTEMPT=1 GITHUB_RUN_ATTEMPT=2 release_run 1 2026-11-17T03:00:00Z
check "정리 job만 재실행: 스테이징에 있는 B의 qa:deploy 유지" has qa:deploy 2
check "정리 job만 재실행: qa/deployed 기록 안 함" not has_status sha-1 qa/deployed

# 18. 배포 후 새 push가 있었는데 이전 커밋을 보고 qa:passed를 붙임
reset_pr stale-approval
A=$(commit app/main.py a18); set_head "$A"; deployed "$A"
B=$(commit app/main.py b18); set_head "$B"
label qa:passed; labels_run labeled "$B" qa:passed
check "배포 안 된 커밋 승인: qa:passed 해제" not has qa:passed
check "배포 안 된 커밋 승인: 안내 코멘트" commented
check "배포 안 된 커밋 승인: 승인 기록 안 함" not has_status "$B" qa/passed
labels_run synchronize "$B"
label qa:passed
check "배포 안 된 커밋 승인: 라벨을 다시 붙여도 Gate 실패" not gate_run "$B"

# 19. 배포된 커밋의 merge-down에 qa:passed, merge-down 두 번이 순서를 바꿔 처리
reset_pr merge-chain
A=$(commit app/main.py a19); set_head "$A"; deployed "$A"
M1=$(merge_master m19a); set_head "$M1"
label qa:passed; labels_run labeled "$M1" qa:passed
check "배포된 커밋의 merge-down 승인: qa/passed 기록" has_status "$M1" qa/passed
M2=$(merge_master m19b)
M3=$(merge_master m19c); set_head "$M3"
labels_run synchronize "$M3"
labels_run synchronize "$M2"
check "merge-down 순서 역전: qa:passed 유지" has qa:passed
check "merge-down 순서 역전: Gate 통과" gate_run "$M3"

# 20. 다른 run이 먼저 지운 라벨(404)
reset_pr gone
A=$(commit app/main.py a20); set_head "$A"
B=$(commit app/main.py b20); set_head "$B"
printf 'qa:deploy\nqa:none\n' > "$GH_STATE/labels_snapshot/1"
check "이미 지워진 라벨 해제: QA Labels 성공" labels_run synchronize "$B" "" 2026-11-17T01:00:00Z
echo 2 > "$GH_STATE/listed_but_removed"
label_deploy 2026-11-17T00:00:00Z 3
label_deploy 2026-11-17T01:00:00Z 1
check "이미 지워진 라벨이 있어도 배포 후 정리 성공" release_run 1 2026-11-17T01:00:00Z
check "이미 지워진 라벨 다음 PR까지 qa:deploy 해제" not has qa:deploy 3

# 21. API 오류를 "없음"으로 취급하지 않음
reset_pr api-error
A=$(commit app/main.py a21); set_head "$A"
approve "$A"
export GH_FAIL=/status
check "상태 조회 실패: QA Labels 실패" not labels_run synchronize "$A"
check "상태 조회 실패: qa:passed 유지" has qa:passed
label_deploy 2026-11-17T01:00:00Z 2
label_deploy 2026-11-17T02:00:00Z 1
export GH_FAIL=status=pending
check "대기 run 조회 실패: 정리 실패" not release_run 1 2026-11-17T02:00:00Z 2
check "대기 run 조회 실패: 다른 PR 라벨 유지" has qa:deploy 2
unset GH_FAIL

# 22. 충돌이 있는 PR의 qa:deploy
reset_pr conflict
A=$(commit app/main.py a22); set_head "$A"
echo false > "$GH_STATE/mergeable/1"
label_deploy 2026-11-17T01:00:00Z; labels_run labeled "$A" qa:deploy
check "충돌 PR: qa:deploy 해제" not has qa:deploy
check "충돌 PR: 안내 코멘트" commented
echo null > "$GH_STATE/mergeable/1"
label_deploy 2026-11-17T01:10:00Z; labels_run labeled "$A" qa:deploy
check "mergeable 계산 중: qa:deploy 유지" has qa:deploy

echo "passed: $pass, failed: $fail"
[ "$fail" -eq 0 ]
