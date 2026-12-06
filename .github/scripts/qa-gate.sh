#!/usr/bin/env bash
# HEAD_SHA가 QA를 통과했는지 판정한다. 판정은 이 커밋에만 적용되므로 다른 커밋의 run이 결과를 바꾸지 못한다.
set -euo pipefail

: "${REPO:?}" "${PR:?}" "${BASE_REF:?}" "${HEAD_SHA:?}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source-path=SCRIPTDIR source=qa-lib.sh
source "${SCRIPT_DIR}/qa-lib.sh"

labels="$(gh api "repos/${REPO}/issues/${PR}/labels?per_page=100" --jq '.[].name')"

if grep -Fxq "qa:skip" <<<"$labels"; then
  echo "QA Gate passed: qa:skip"
  exit 0
fi

if grep -Fxq "qa:passed" <<<"$labels"; then
  if commit_status_success "$HEAD_SHA" "qa/passed"; then
    echo "QA Gate passed: qa:passed on ${HEAD_SHA}"
    exit 0
  fi
  echo "::warning::qa:passed가 붙어 있지만 ${HEAD_SHA}에 대한 승인이 아닙니다. 이 커밋을 검수한 뒤 라벨을 다시 붙여 주세요."
fi

if bash "${SCRIPT_DIR}/qa-exempt.sh"; then
  echo "QA Gate passed: QA 면제 경로만 변경"
  exit 0
fi

echo "::error::현재 커밋의 qa:passed 또는 qa:skip이 필요합니다(면제 경로만 바꾼 PR은 자동 통과)."
exit 1
