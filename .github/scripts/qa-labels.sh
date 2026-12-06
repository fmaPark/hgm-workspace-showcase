#!/usr/bin/env bash
# qa-gate.yml에서 PR의 qa:deploy·qa:passed·qa:none 라벨과 qa/passed 커밋 상태를 조정한다.
set -euo pipefail

: "${REPO:?}" "${PR:?}" "${ACTION:?}" "${BASE_REF:?}" "${HEAD_SHA:?}"
LABEL="${LABEL:-}"
EVENT_TIME="${EVENT_TIME:-}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source-path=SCRIPTDIR source=qa-lib.sh
source "${SCRIPT_DIR}/qa-lib.sh"

LABELS="$(gh api "repos/${REPO}/issues/${PR}/labels?per_page=100" --jq '.[].name')"

has_label() {
  grep -Fxq "$1" <<<"$LABELS"
}

# 이후 push가 있었으면 라벨은 최신 커밋의 run에 맡기고 이 run은 바꾸지 않는다.
head_moved() {
  local current
  current="$(gh api "repos/${REPO}/pulls/${PR}" --jq '.head.sha')" || exit 1
  if [ "$current" != "$HEAD_SHA" ]; then
    echo "PR head moved to ${current}; leaving labels to its run"
    return 0
  fi
  return 1
}

add_label() {
  head_moved && return 0
  echo "Adding $1"
  gh api -X POST "repos/${REPO}/issues/${PR}/labels" -f "labels[]=$1" > /dev/null
}

remove_label() {
  head_moved && return 0
  echo "Removing $1"
  delete_label "$PR" "$1"
}

comment() {
  gh api -X POST "repos/${REPO}/issues/${PR}/comments" -f body="$1" > /dev/null
}

# QA는 스테이징에 배포된 커밋을 검수한다. qa:passed가 붙은 head가 배포된 커밋(또는 그 merge-down)일 때만 승인으로 기록한다.
# 배포 후 새 push가 있었는데 이전 커밋을 보고 라벨을 붙인 경우 승인하지 않는다.
if [ "$ACTION" = "labeled" ] && [ "$LABEL" = "qa:passed" ]; then
  if status_through_merge_downs "$HEAD_SHA" "qa/deployed"; then
    set_commit_status "$HEAD_SHA" "qa/passed" "qa:passed labeled on this commit"
  else
    echo "::warning::${HEAD_SHA}는 스테이징에 배포된 커밋이 아니라 qa:passed를 해제합니다."
    remove_label "qa:passed"
    comment "\`qa:passed\`를 해제했습니다. 현재 head(${HEAD_SHA:0:7})는 스테이징에 배포된 커밋이 아닙니다. \`qa:deploy\`로 배포해 검수한 뒤 다시 붙여 주세요."
  fi
fi

# 충돌이 있는 PR에는 pull_request 워크플로가 실행되지 않아 qa:deploy를 붙여도 배포되지 않는다.
if [ "$ACTION" = "labeled" ] && [ "$LABEL" = "qa:deploy" ]; then
  mergeable=null
  for _ in 1 2 3 4 5; do
    mergeable="$(gh api "repos/${REPO}/pulls/${PR}" --jq '.mergeable')"
    [ "$mergeable" = "null" ] || break
    sleep "${MERGEABLE_RETRY_SECONDS:-3}"
  done
  if [ "$mergeable" = "false" ]; then
    remove_label "qa:deploy"
    comment "\`qa:deploy\`를 해제했습니다. master와 충돌이 있어 배포 워크플로가 실행되지 않습니다. 충돌을 해결한 뒤 다시 붙여 주세요."
  fi
fi

# 스테이징 코드와 PR head가 달라지므로 새 커밋이 오면 merge-down이어도 qa:deploy를 해제한다.
# 닫혀 있는 동안 다른 PR이 배포됐을 수 있으므로 다시 열 때도 해제한다.
# 이벤트 이후에 붙은 qa:deploy는 새 head에 대한 배포 요청이므로 같은 run을 재실행해도 남긴다.
if { [ "$ACTION" = "synchronize" ] || [ "$ACTION" = "reopened" ]; } && has_label "qa:deploy"; then
  deploy_labeled_at="$(bash "${SCRIPT_DIR}/qa-deploy-labeled-at.sh" "$PR")"
  if [ -n "$EVENT_TIME" ] && [[ "$deploy_labeled_at" > "$EVENT_TIME" ]]; then
    echo "qa:deploy labeled at ${deploy_labeled_at}, after this ${ACTION} (${EVENT_TIME}); keeping it"
  else
    remove_label "qa:deploy"
  fi
fi

# 현재 head가 승인됐거나 승인된 커밋의 충돌 없는 merge-down이면 유지한다.
# 같은 run을 재실행하거나, 승인이나 merge-down이 순서를 바꿔 처리된 경우도 같다.
# 닫혀 있는 동안 push된 커밋에는 synchronize가 오지 않으므로 다시 열 때도 확인한다.
if { [ "$ACTION" = "synchronize" ] || [ "$ACTION" = "reopened" ]; } && has_label "qa:passed"; then
  if status_through_merge_downs "$HEAD_SHA" "qa/passed"; then
    if ! commit_status_success "$HEAD_SHA" "qa/passed"; then
      echo "Clean merge-down of an approved commit from ${BASE_REF}; keeping qa:passed"
      set_commit_status "$HEAD_SHA" "qa/passed" "clean merge-down of an approved commit"
    fi
  else
    remove_label "qa:passed"
  fi
fi

# qa:none은 표시용이다. QA Gate는 이 라벨 대신 면제 여부를 직접 계산한다.
if bash "${SCRIPT_DIR}/qa-exempt.sh"; then
  has_label "qa:none" || add_label "qa:none"
else
  if has_label "qa:none"; then
    remove_label "qa:none"
  fi
fi
