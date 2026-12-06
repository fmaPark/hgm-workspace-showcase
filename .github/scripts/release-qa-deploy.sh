#!/usr/bin/env bash
# Staging 배포가 끝난 뒤 배포된 커밋에 qa/deployed 상태를 남기고 다른 열린 PR의 qa:deploy를 해제한다.
# 배포를 기다리는 요청은 남긴다. 대기 run이 있는 PR과, 이 run이 시작된 뒤 라벨이 붙은 PR이다.
# 뒤 요청에 밀려 대기 run이 취소된 요청은 대기 run이 없으므로 해제된다.
set -euo pipefail

: "${REPO:?}" "${GITHUB_RUN_ID:?}" "${HEAD_SHA:?}"
CURRENT_PR="${CURRENT_PR:-}"
[ -n "$CURRENT_PR" ] || exit 0
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source-path=SCRIPTDIR source=qa-lib.sh
source "${SCRIPT_DIR}/qa-lib.sh"

# "Re-run failed jobs"로 이 job만 다시 돌면 배포 job은 이전 attempt 결과를 재사용한다.
# 그사이 다른 PR이 배포됐을 수 있으므로 이번 attempt에서 배포한 경우에만 정리한다.
if [ -n "${DEPLOY_ATTEMPT:-}" ] && [ "$DEPLOY_ATTEMPT" != "${GITHUB_RUN_ATTEMPT:-}" ]; then
  echo "::notice::배포는 attempt ${DEPLOY_ATTEMPT}에서 실행됐습니다. 이번 attempt(${GITHUB_RUN_ATTEMPT})에서는 라벨을 정리하지 않습니다."
  exit 0
fi

set_commit_status "$HEAD_SHA" "qa/deployed" "deployed to Staging"

run="$(gh api "repos/${REPO}/actions/runs/${GITHUB_RUN_ID}" --jq '[.workflow_id, .run_started_at] | @tsv')"
IFS=$'\t' read -r workflow_id started <<<"$run"

runs_url="repos/${REPO}/actions/workflows/${workflow_id}/runs?event=pull_request&per_page=100"
pending="$(gh api --paginate "${runs_url}&status=pending" --jq '.workflow_runs[] | .pull_requests[].number')"
queued="$(gh api --paginate "${runs_url}&status=queued" --jq '.workflow_runs[] | .pull_requests[].number')"
waiting="$(printf '%s\n%s\n' "$pending" "$queued")"

open_prs="$(gh api --paginate "repos/${REPO}/pulls?state=open&per_page=100" \
  --jq '.[] | select(any(.labels[]; .name == "qa:deploy")) | .number')"

for pr in $open_prs; do
  [ "$pr" != "$CURRENT_PR" ] || continue
  if grep -Fxq "$pr" <<<"$waiting"; then
    echo "Keeping qa:deploy on #${pr}: deploy run is waiting"
    continue
  fi
  labeled="$(bash "${SCRIPT_DIR}/qa-deploy-labeled-at.sh" "$pr")"
  if [[ "$labeled" > "$started" ]]; then
    echo "Keeping qa:deploy on #${pr}: requested at ${labeled}, after this run started (${started})"
    continue
  fi
  echo "Removing qa:deploy from #${pr}"
  delete_label "$pr" "qa:deploy"
done
