# FE 규칙 예시

`rules/frontend/` 규칙의 Bad/Good 예시다. 예산(10KB)을 지키려고 규칙 파일에서 분리했다. 절 제목의 ID는 규칙 ID와 같다.

## 로직·에러

### [FE-LOGIC-01] API 타입이 문자열인 식별자와 클라이언트 임시 ID를 `Number()`로 변환하지 않는다

```ts
// Bad
guildId: Number(trimmed)
// Good
guildId: trimmed            // Guild ID는 API 타입이 string
badge_id: Number(badgeId)    // API 타입이 number인 ID는 변환해도 된다
```

### [FE-LOGIC-02] 제출 흐름의 검증은 저장·업로드 같은 부수효과보다 먼저 한다

```ts
// Bad
await ensureDraft(); await uploadAttachments(); if (!isLineValid) return;
// Good
if (!isLineValid) return; await ensureDraft(); await uploadAttachments();
```

### [FE-LOGIC-03] API 응답 에러가 아닌 예외를 잡으면 사용자 안내만 하고 끝내지 않고, 기록하거나 다시 던진다

```ts
// Bad
catch (error) { toast.error('실패했습니다.'); }
// Good
catch (error) { toast.error('실패했습니다.'); if (!isApiError(error)) throw error; }
```

### [FE-LOGIC-04] API 에러 분기는 `status`·`code`로 하고 `detail` 문자열을 파싱하지 않는다

```ts
// Bad
if (error.detail.includes('이미 존재')) ...
// Good
if (error.status === 409 && error.code === 'DUPLICATE_NAME') ...
```

### [FE-LOGIC-05] 주석에 PR·이슈 번호(`// TODO(#이슈):`는 허용), 변경 이력, 주석 처리된 코드를 남기지 않는다

```ts
// Bad
// PR #70 후속 이슈에서 서버 연동
// Good
// TODO(#412): 서버 정렬이 지원되면 클라이언트 정렬 제거
```

## 서버 상태

### [FE-DATA-01] 서버 데이터는 `useEffect`로 가져오지 않고 query 훅으로 가져온다

```tsx
// Bad
useEffect(() => { promptsApi.list().then(setPrompts); }, []);
// Good
const { data: prompts } = usePromptList();
```

### [FE-DATA-02] 인증 세션(토큰·현재 사용자)을 뺀 서버 데이터를 클라이언트 상태 스토어에 복사하지 않는다

```ts
// Bad
useEffect(() => { if (prompts) usePromptStore.getState().setPrompts(prompts); }, [prompts]);
// Good
const { data: prompts } = usePromptList();  // 쓰는 곳에서 query 훅을 그대로 읽는다
```

### [FE-DATA-03] queryKey는 기능별 키 팩토리로 만들고 배열 리터럴을 직접 쓰지 않는다

```ts
// Bad
useQuery({ queryKey: ['prompts', id], ... })
// Good
useQuery({ queryKey: promptKeys.detail(id), ... })
```

### [FE-DATA-04] mutation 성공 후 영향을 받는 모든 키를 무효화한다

```ts
// Bad
onSuccess: () => qc.invalidateQueries({ queryKey: roleKeys.lists() })
// Good
onSuccess: () => { qc.invalidateQueries({ queryKey: roleKeys.all }); qc.invalidateQueries({ queryKey: memberKeys.all }); }  // 역할 변경은 회원 목록의 역할 표시에도 영향
```

### [FE-DATA-05] 권한이 없으면 실패하는 쿼리는 `enabled`로 권한이 있을 때만 실행한다

```ts
// Bad
const pending = usePendingApprovals();
// Good
const pending = usePendingApprovals({ enabled: canApprove === true });
```

### [FE-DATA-06] 컴포넌트 props에 응답 타입(`*Response`)을 받지 않는다

```ts
// Bad
interface MeetingCardProps { meeting: MeetingResponse }
// Good
interface MeetingCardProps { meeting: Meeting }
```

## 인증·권한·환경

### [FE-AUTH-01] 권한이 필요한 화면은 그 라우트에 필요한 권한으로 감싼다

```tsx
// Bad (approval/layout.tsx 하나로 전부 통과)
hasAny(['approval:read', 'approval:create', 'approval:approve'])
// Good (drafts/new/page.tsx)
<PermissionGate permission="approval:create"><ApprovalDraftNewPage /></PermissionGate>
```

### [FE-AUTH-02] 권한 판정은 공용 판정 훅·함수를 거치고, 화면 코드에서 사용자의 역할·권한 목록을 직접 비교하지 않는다

```ts
// Bad
const canEdit = user?.permissions.includes('prompt:update');
// Good
const canEdit = usePermission('prompt:update');
```

### [FE-AUTH-03] `NEXT_PUBLIC_*` 환경 변수에 비밀 값을 넣지 않는다

```ts
// Bad
NEXT_PUBLIC_PLANE_API_KEY=...
// Good
NEXT_PUBLIC_API_BASE_URL=/api
```

### [FE-AUTH-04] 백엔드 API 주소를 코드에 적지 않고 `apiClient`나 `NEXT_PUBLIC_API_BASE_URL`을 거친다

```ts
// Bad
await fetch('https://workspace.example.com/api/meetings')
await fetch('/api/meetings')
// Good
await apiClient.get('/meetings')
```

## 폼·UI

### [FE-UI-01] 폼 값 타입은 zod 스키마에서 `z.infer`로 파생하고 `zodResolver`로 검증한다

```ts
// Bad
interface FormValues { title: string }  // + 수동 검증
// Good
type FormValues = z.infer<typeof schema>; useForm<FormValues>({ resolver: zodResolver(schema) });
```

### [FE-UI-02] `useForm`의 `defaultValues`에 모든 필드의 초기값을 둔다

```ts
// Bad
defaultValues: { title: '' }
// Good
defaultValues: { title: '', type: '', memo: '' }
```

### [FE-UI-03] controlled 입력의 빈 값은 `''`로 두고 `undefined`로 바꾸지 않는다

```tsx
// Bad
<Select value={type || undefined} />
// Good
<Select value={type} />
```

### [FE-UI-04] 되돌릴 수 없는 동작은 결과를 설명하는 확인 단계를 거치고, 처리 중에는 확인을 다시 누를 수 없게 한다

```tsx
// Bad
<ConfirmDialog title="삭제하시겠습니까?" onConfirm={remove} />
// Good
<ConfirmDialog description="삭제한 문서는 복구할 수 없습니다." variant="destructive" loading={m.isPending} ... />
```

### [FE-UI-05] 색 토큰을 추가할 때 `:root`와 `.dark`에 값을 모두 정의하고 `@theme inline`에 등록한다

```css
/* Bad */ :root { --success: ...; }
/* Good */ :root { --success: ...; } .dark { --success: ...; } @theme inline { --color-success: var(--success); }
```

### [FE-UI-06] shadcn CLI로 생성한 UI 파일을 고치면 파일 상단에 변경 이유 주석을 남긴다

```tsx
// Good (파일 첫 줄)
// shadcn 원본 대비 변경: loading 상태에서 확인 버튼 비활성화
```

### [FE-UI-07] 클릭 가능한 요소는 `<button>`·`<a>`로 만들고, 아이콘만 있는 버튼에는 `aria-label`을 둔다

```tsx
// Bad
<div onClick={onClose}><X /></div>
// Good
<Button size="icon" aria-label="닫기" onClick={onClose}><X /></Button>
```

### [FE-UI-08] UI 컴포넌트는 shadcn/ui(`components/ui/`)로 만들고 다른 UI 컴포넌트 라이브러리를 추가하지 않는다

```tsx
// Bad
import { Modal } from 'antd'
// Good (npx shadcn@latest add dialog 로 추가)
import { Dialog, DialogContent } from '@/components/ui/dialog'
```

## 구조

### [FE-DIR-01] feature의 `index.ts`는 `app/`이 렌더링하는 진입 컴포넌트의 re-export만 둔다

```ts
// Bad
export { usePromptList } from './hooks/use-prompt-list';
// Good
export { PromptListPage } from './components/prompt-list-page';
```

## 테스트

### [FE-TEST-01] 권한 계산, 폼 → 요청 페이로드 변환, 파싱·목록 가공 로직을 바꾸면 테스트를 함께 넣는다

```ts
// Bad: toDraftPayload()의 결재선 변환을 바꾸고 테스트를 넣지 않음
// Good
it('결재선 단계를 순서대로 payload에 담는다', () => {
  expect(toDraftPayload(form).steps.map((s) => s.order)).toEqual([1, 2]);
});
```

### [FE-TEST-02] 모킹은 엔드포인트 함수에서 하고 `apiClient`·`axios`나 같은 feature의 훅·스토어·매퍼는 모킹하지 않는다

```ts
// Bad
vi.mock('@/lib/hooks/use-roles', () => ({ useRoles: () => ({ data: [] }) }));
// Good
vi.spyOn(rolesApi, 'list').mockResolvedValue([]);
```

### [FE-TEST-03] 테스트에서 임의 시간 대기를 쓰지 않고, 시각은 타임존 오프셋을 넣어 고정한다

```ts
// Bad
await new Promise((r) => setTimeout(r, 500)); vi.setSystemTime(new Date('2026-10-08T09:00'));
// Good
await screen.findByText('저장했습니다.'); vi.setSystemTime(new Date('2026-10-08T09:00:00+09:00'));
```

## 린트 기준선

### [FE-LINT-01] 일반 PR에서 `eslint-suppressions.json`의 항목·개수를 늘리거나 `--max-warnings` 값을 올리지 않는다

```jsonc
// Bad (기능 PR의 eslint-suppressions.json diff)
"components/meeting-card.tsx": { "no-restricted-syntax": { "count": 3 } }  // 2 → 3
// Good: 위반을 고치고, 줄어든 항목은 npm run lint:prune으로 지운다
```

