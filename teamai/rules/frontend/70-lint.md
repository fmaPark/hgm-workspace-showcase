## 린트 기준선

### [FE-LINT-01] 일반 PR에서 `eslint-suppressions.json`의 항목·개수를 늘리거나 `--max-warnings` 값을 올리지 않는다
- 이유: 새 위반을 기준선에 넣으면 CI가 통과해 린트가 무력해진다. `npm run lint:suppress`는 규칙 도입이나 기준선 재생성 PR에서만 쓴다
- 범위: `frontend/eslint-suppressions.json`, `frontend/package.json`의 `lint` 스크립트
- 수준: 필수
