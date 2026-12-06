// @vitest-environment jsdom

import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { PermissionGate } from '@/registry/default/blocks/permission-gate'

const mocks = vi.hoisted(() => ({
  allowed: false,
  ready: false,
}))

vi.mock('@/lib/hooks/use-current-user-sync', () => ({
  useCurrentUserSnapshotReady: () => mocks.ready,
}))

vi.mock('@/lib/stores/auth-store', () => ({
  useAuthStore: (
    selector: (state: { hasAnyPermission: (permissions: string[]) => boolean }) => unknown,
  ) => selector({ hasAnyPermission: () => mocks.allowed }),
}))

afterEach(() => {
  cleanup()
  mocks.allowed = false
  mocks.ready = false
})

describe('PermissionGate', () => {
  it('이전 스냅샷에 권한이 없으면 최신 조회가 끝날 때까지 fallback을 숨긴다', () => {
    render(
      <PermissionGate permissions={['approval:approve']} fallback={<p>권한 없음</p>}>
        <p>결재함</p>
      </PermissionGate>,
    )

    expect(screen.queryByText('권한 없음')).toBeNull()
    expect(screen.queryByText('결재함')).toBeNull()
  })

  it('최신 조회 뒤에도 권한이 없으면 fallback을 표시한다', () => {
    mocks.ready = true

    render(
      <PermissionGate permissions={['approval:approve']} fallback={<p>권한 없음</p>}>
        <p>결재함</p>
      </PermissionGate>,
    )

    expect(screen.getByText('권한 없음')).toBeTruthy()
  })

  it('기존 스냅샷에 권한이 있으면 조회를 기다리지 않고 내용을 표시한다', () => {
    mocks.allowed = true

    render(
      <PermissionGate permissions={['approval:approve']} fallback={<p>권한 없음</p>}>
        <p>결재함</p>
      </PermissionGate>,
    )

    expect(screen.getByText('결재함')).toBeTruthy()
  })
})
