// @vitest-environment jsdom

import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { User } from '@/lib/api/types'
import { useAuthStore } from '@/lib/stores/auth-store'
import {
  CURRENT_USER_SYNC_STALE_MS,
  isCurrentUserSessionInvalid,
  shouldRefreshCurrentUser,
  useCurrentUserSync,
} from './use-current-user-sync'

const mocks = vi.hoisted(() => ({
  getCurrentUser: vi.fn(),
  pathname: '/approval/inbox',
  replace: vi.fn(),
}))

vi.mock('next/navigation', () => ({
  usePathname: () => mocks.pathname,
  useRouter: () => ({ replace: mocks.replace }),
}))

vi.mock('@/lib/api/auth', () => ({
  authApi: { getCurrentUser: mocks.getCurrentUser },
}))

const previousUser = {
  id: 1,
  roles: ['user'],
  permissions: ['approval:read'],
} as User

const refreshedUser = {
  ...previousUser,
  permissions: ['approval:approve'],
} as User

beforeEach(() => {
  vi.resetAllMocks()
  mocks.pathname = '/approval/inbox'
  useAuthStore.setState({
    user: previousUser,
    token: 'access-token',
    refreshToken: 'refresh-token',
    isAuthenticated: true,
    userSynced: false,
    userSyncedPathname: null,
    lastUserSyncAt: null,
  })
})

afterEach(() => {
  cleanup()
  useAuthStore.getState().clearAuth()
})

describe('current user sync policy', () => {
  it('마지막 정상 조회 후 60초 동안은 서버 재조회를 생략한다', () => {
    const now = 1_000_000

    expect(shouldRefreshCurrentUser(now - CURRENT_USER_SYNC_STALE_MS + 1, now)).toBe(false)
    expect(shouldRefreshCurrentUser(now - CURRENT_USER_SYNC_STALE_MS, now)).toBe(true)
    expect(shouldRefreshCurrentUser(null, now)).toBe(true)
  })

  it.each([400, 403])('%i 응답은 세션 폐기 대상으로 분류한다', (status) => {
    expect(isCurrentUserSessionInvalid({ response: { status } })).toBe(true)
  })

  it.each([undefined, 500])('%s 응답은 기존 세션을 유지할 수 있는 실패로 분류한다', (status) => {
    const error = status === undefined ? new Error('network') : { response: { status } }
    expect(isCurrentUserSessionInvalid(error)).toBe(false)
  })
})

describe('useCurrentUserSync', () => {
  it('신선한 사용자 스냅샷은 경로만 완료 처리하고 API를 다시 호출하지 않는다', async () => {
    useAuthStore.setState({ lastUserSyncAt: Date.now() })

    renderHook(() => useCurrentUserSync())

    await waitFor(() => {
      expect(useAuthStore.getState()).toMatchObject({
        userSynced: true,
        userSyncedPathname: '/approval/inbox',
      })
    })
    expect(mocks.getCurrentUser).not.toHaveBeenCalled()
  })

  it('만료된 스냅샷은 최신 사용자로 교체하고 탭 포커스에서도 만료 여부를 확인한다', async () => {
    mocks.getCurrentUser.mockResolvedValue(refreshedUser)

    renderHook(() => useCurrentUserSync())

    await waitFor(() => expect(mocks.getCurrentUser).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(useAuthStore.getState().user).toBe(refreshedUser))

    act(() => window.dispatchEvent(new Event('focus')))
    expect(mocks.getCurrentUser).toHaveBeenCalledTimes(1)

    useAuthStore.setState({ lastUserSyncAt: Date.now() - CURRENT_USER_SYNC_STALE_MS })
    act(() => window.dispatchEvent(new Event('focus')))
    await waitFor(() => expect(mocks.getCurrentUser).toHaveBeenCalledTimes(2))
  })

  it.each([400, 403])('%i 응답이면 인증 상태를 폐기하고 로그인 화면으로 보낸다', async (status) => {
    mocks.getCurrentUser.mockRejectedValue({ response: { status } })

    renderHook(() => useCurrentUserSync())

    await waitFor(() => expect(mocks.replace).toHaveBeenCalledWith('/login'))
    expect(useAuthStore.getState()).toMatchObject({
      user: null,
      isAuthenticated: false,
      lastUserSyncAt: null,
    })
  })

  it('네트워크 실패는 기존 세션을 유지하고 현재 경로의 대기만 끝낸다', async () => {
    mocks.getCurrentUser.mockRejectedValue(new Error('network'))

    renderHook(() => useCurrentUserSync())

    await waitFor(() => {
      expect(useAuthStore.getState()).toMatchObject({
        user: previousUser,
        isAuthenticated: true,
        userSynced: true,
        userSyncedPathname: '/approval/inbox',
      })
    })
    expect(mocks.replace).not.toHaveBeenCalled()
  })
})
