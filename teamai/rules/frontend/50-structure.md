## 구조

### [FE-DIR-01] feature의 `index.ts`는 `app/`이 렌더링하는 진입 컴포넌트의 re-export만 둔다
- 이유: 훅·API·타입을 올리면 feature 내부가 공개 API가 되어 경계가 무너진다
- 범위: `frontend/features/*/index.ts`
- 수준: 권장
