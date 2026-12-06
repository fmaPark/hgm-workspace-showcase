#!/usr/bin/env bash
# PR에 qa:deploy가 마지막으로 붙은 시각(ISO 8601 UTC)을 출력한다. 붙은 적이 없으면 빈 줄.
set -euo pipefail

: "${REPO:?}" "${1:?PR number}"

gh api --paginate "repos/${REPO}/issues/$1/events?per_page=100" \
  --jq '.[] | select(.event == "labeled" and .label.name == "qa:deploy") | .created_at' \
  | tail -n 1
