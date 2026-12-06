export type AccessGuardState = 'allow' | 'wait' | 'deny'

/**
 * 이미 허용되는 화면은 즉시 렌더하고, 거부 판단만 최신 사용자 조회 이후로 미룬다.
 * 백엔드 권한 검사가 최종 통제이므로 동기화 전의 일시적인 허용은 안전하다.
 */
export function resolveAccessGuardState(
  allowed: boolean,
  userSnapshotReady: boolean,
): AccessGuardState {
  if (allowed) return 'allow'
  return userSnapshotReady ? 'deny' : 'wait'
}
