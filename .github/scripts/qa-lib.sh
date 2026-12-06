# shellcheck shell=bash
# QA 스크립트 공용 함수. REPO가 설정된 상태에서 source한다.
# 조건문 안에서 불리는 함수는 set -e가 꺼지므로 API 오류는 직접 exit 1로 끝낸다.

# SHA에 CONTEXT=success 커밋 상태가 있으면 0.
commit_status_success() { # SHA CONTEXT
  local state
  state="$(gh api "repos/${REPO}/commits/$1/status" \
    --jq "[.statuses[] | select(.context == \"$2\")][0].state")" || exit 1
  [ "$state" = "success" ]
}

set_commit_status() { # SHA CONTEXT DESCRIPTION
  echo "Recording $2 on $1"
  gh api -X POST "repos/${REPO}/statuses/$1" \
    -f state=success -f context="$2" -f description="$3" > /dev/null || exit 1
}

# 동시에 실행된 다른 run이 먼저 지웠으면 404가 오므로 성공으로 본다.
delete_label() { # PR LABEL
  local err
  if err="$(gh api -X DELETE "repos/${REPO}/issues/$1/labels/${2//:/%3A}" 2>&1 > /dev/null)"; then
    return 0
  fi
  if grep -q 'HTTP 404' <<<"$err"; then
    echo "$2 is already removed from #$1"
    return 0
  fi
  echo "$err" >&2
  exit 1
}

# SHA 자체, 또는 SHA에서 충돌 없는 base merge-down만 거슬러 올라간 첫 부모 중 하나에 CONTEXT=success가 있으면 0.
# merge-down은 둘째 부모가 base의 조상이고 트리가 자동 머지 결과와 같은 merge 커밋이다. BASE_REF가 필요하다.
status_through_merge_downs() { # SHA CONTEXT
  local commit="$1" depth=0 merged
  local -a parents
  while [ "$depth" -lt 50 ]; do
    commit_status_success "$commit" "$2" && return 0
    read -r -a parents <<<"$(git rev-list --parents -n 1 "$commit")"
    [ "${#parents[@]}" -eq 3 ] || return 1
    git merge-base --is-ancestor "${parents[2]}" "origin/${BASE_REF}" || return 1
    merged="$(git merge-tree --write-tree "${parents[1]}" "${parents[2]}")" || return 1
    [ "$(head -n 1 <<<"$merged")" = "$(git rev-parse "${commit}^{tree}")" ] || return 1
    commit="${parents[1]}"
    depth=$((depth + 1))
  done
  return 1
}
