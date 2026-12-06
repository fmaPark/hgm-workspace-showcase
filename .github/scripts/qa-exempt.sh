#!/usr/bin/env bash
# HEAD_SHA의 변경 파일이 모두 QA 면제 경로면 0, 아니면 1로 끝난다.
set -euo pipefail

: "${BASE_REF:?}" "${HEAD_SHA:?}"
EXEMPT_FILE=".github/qa-exempt-paths.txt"

mapfile -t patterns < <(
  git show "origin/${BASE_REF}:${EXEMPT_FILE}" 2>/dev/null \
    | sed -e 's/#.*//' -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' \
    | grep -v '^$' || true
)
[ "${#patterns[@]}" -gt 0 ] || exit 1

# -z 없이는 core.quotePath 기본값 때문에 한글 등 비ASCII 경로가 이스케이프되어 패턴과 맞지 않는다.
mapfile -d '' -t files < <(
  git diff -z --name-only --no-renames "$(git merge-base "origin/${BASE_REF}" "$HEAD_SHA")" "$HEAD_SHA"
)
[ "${#files[@]}" -gt 0 ] || exit 1

for file in "${files[@]}"; do
  matched=false
  for pattern in "${patterns[@]}"; do
    # shellcheck disable=SC2053
    if [[ $file == $pattern ]]; then
      matched=true
      break
    fi
  done
  if [ "$matched" = false ]; then
    echo "Not exempt: $file"
    exit 1
  fi
done
