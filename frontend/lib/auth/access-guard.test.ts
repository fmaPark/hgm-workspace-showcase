import { describe, expect, it } from 'vitest'
import { resolveAccessGuardState } from './access-guard'

describe('resolveAccessGuardState', () => {
  it('이전 스냅샷에서 권한이 없으면 최신 조회가 끝날 때까지 기다린다', () => {
    expect(resolveAccessGuardState(false, false)).toBe('wait')
  })

  it('최신 조회 이후에도 권한이 없을 때만 거부한다', () => {
    expect(resolveAccessGuardState(false, true)).toBe('deny')
  })

  it('기존 스냅샷이 허용하면 동기화를 기다리지 않고 렌더한다', () => {
    expect(resolveAccessGuardState(true, false)).toBe('allow')
  })
})
