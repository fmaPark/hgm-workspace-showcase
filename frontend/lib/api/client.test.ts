import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { LoginResponse } from './types'

const authStoreMocks = vi.hoisted(() => ({
  setAuth: vi.fn(),
  clearAuth: vi.fn(),
}))

vi.mock('@/lib/stores/auth-store', () => ({
  useAuthStore: {
    getState: () => authStoreMocks,
  },
}))

vi.mock('@/lib/registration-ticket', () => ({
  getRegistrationTicket: () => null,
}))

import apiClient, { applyRefreshedSession } from './client'
import { ApiError } from './api-error'

describe('applyRefreshedSession', () => {
  beforeEach(() => {
    authStoreMocks.setAuth.mockReset()
  })

  it('회전된 토큰과 최신 권한 사용자를 Zustand 세션에 함께 반영한다', () => {
    const response = {
      access_token: 'new-access-token',
      refresh_token: 'new-refresh-token',
      token_type: 'bearer',
      user: {
        id: 1,
        username: 'member',
        email: 'member@gmail.com',
        is_active: true,
        is_verified: true,
        created_at: '2026-10-13T00:00:00Z',
        updated_at: '2026-10-13T00:00:00Z',
        last_login_at: null,
        roles: ['user'],
        permissions: ['approval:create'],
        authorized_part_ids: [],
      },
    } satisfies LoginResponse

    applyRefreshedSession(response)

    expect(authStoreMocks.setAuth).toHaveBeenCalledWith(
      response.user,
      'new-access-token',
      'new-refresh-token',
    )
  })
})

describe('apiClient 오류 경계', () => {
  it('가입 티켓 요청의 HTTP 오류를 ApiError로 전달한다', async () => {
    const request = apiClient.get('/registration/me', {
      adapter: async (config) => {
        throw Object.assign(new Error('request failed'), { isAxiosError: true, config, response: {
          config,
          data: { detail: '요청이 너무 많습니다.', code: 'UPSTREAM_RATE_LIMITED' },
          headers: { 'Retry-After': '4' },
          status: 429,
          statusText: 'Too Many Requests',
        } })
      },
    })

    await expect(request).rejects.toMatchObject({
      status: 429,
      detail: '요청이 너무 많습니다.',
      code: 'UPSTREAM_RATE_LIMITED',
      retryAfter: 4,
    })
    await expect(request).rejects.toBeInstanceOf(ApiError)
    expect(authStoreMocks.clearAuth).not.toHaveBeenCalled()
  })

  it('가입 티켓의 401은 서비스 세션을 갱신하거나 로그아웃하지 않는다', async () => {
    let calls = 0
    const request = apiClient.get('/registration/me', {
      adapter: async (config) => {
        calls += 1
        throw Object.assign(new Error('ticket expired'), { isAxiosError: true, config, response: {
          config,
          data: { detail: '가입 티켓이 만료되었습니다.' },
          headers: {},
          status: 401,
          statusText: 'Unauthorized',
        } })
      },
    })

    await expect(request).rejects.toMatchObject({ status: 401, detail: '가입 티켓이 만료되었습니다.' })
    expect(calls).toBe(1)
    expect(authStoreMocks.clearAuth).not.toHaveBeenCalled()
  })
})
