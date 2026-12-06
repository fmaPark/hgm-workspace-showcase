#!/usr/bin/env bash
# Staging 배포 직전에 이 run의 배포 요청이 아직 유효한지 확인해 GITHUB_OUTPUT에 valid=true|false를 남긴다.
# 대기하거나 재시도된 run이 이미 해제된 요청이나 지난 커밋을 배포하지 않게 한다.
set -euo pipefail

: "${REPO:?}" "${PR:?}" "${HEAD_SHA:?}"

info="$(gh api "repos/${REPO}/pulls/${PR}" \
  --jq '[.state, .head.sha, any(.labels[]; .name == "qa:deploy")] | @tsv')"
IFS=$'\t' read -r state head has_label <<<"$info"

reason=""
if [ "$state" != "open" ]; then
  reason="PR이 ${state} 상태"
elif [ "$has_label" != "true" ]; then
  reason="qa:deploy가 해제됨"
elif [ "$head" != "$HEAD_SHA" ]; then
  reason="PR head가 ${head}로 바뀜"
fi

if [ -n "$reason" ]; then
  echo "::notice::배포를 건너뜁니다: ${reason}. 이 run의 요청(${HEAD_SHA})은 더 이상 유효하지 않습니다."
  echo "valid=false" >> "${GITHUB_OUTPUT:-/dev/null}"
else
  echo "Deploy request for #${PR} at ${HEAD_SHA} is valid"
  echo "valid=true" >> "${GITHUB_OUTPUT:-/dev/null}"
fi
