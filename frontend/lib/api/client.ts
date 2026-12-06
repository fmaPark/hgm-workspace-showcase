import axios, { type AxiosError, type InternalAxiosRequestConfig } from 'axios'
import { useAuthStore } from '@/lib/stores/auth-store'
import { getRegistrationTicket } from '@/lib/registration-ticket'
import type { LoginResponse } from '@/lib/api/types'
import { toApiError } from './api-error'

const apiClient = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_BASE_URL || '/api',
  headers: { 'Content-Type': 'application/json' },
  timeout: 30_000,
})

// ─── Request Interceptor ─────────────────────────────────

/** 서비스 세션이 아니라 가입 티켓으로 인증하는 경로. 신청자는 아직 users 행이 없다. */
const TICKET_AUTH_PATHS = ['/registration/apply', '/registration/me']

function usesRegistrationTicket(url?: string): boolean {
  return !!url && TICKET_AUTH_PATHS.some((path) => url.startsWith(path))
}

apiClient.interceptors.request.use((config) => {
  // /token/refresh 는 호출부에서 refresh token 을 직접 헤더에 싣는다.
  // 만료된 access token 으로 덮어쓰면 갱신이 항상 401 로 실패한다.
  if (config.url === '/token/refresh') {
    return config
  }
  if (usesRegistrationTicket(config.url)) {
    const ticket = getRegistrationTicket()
    if (ticket) {
      config.headers.Authorization = `Bearer ${ticket}`
    }
    return config
  }
  const token = localStorage.getItem('user-token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// ─── Response Interceptor (Token Refresh) ────────────────
// Legacy api.js 라인 132-187 패턴 포팅 + 동시 401 큐잉 개선

let isRefreshing = false
let failedQueue: {
  resolve: (token: string) => void
  reject: (error: unknown) => void
}[] = []

function processQueue(error: unknown, token: string | null) {
  failedQueue.forEach(({ resolve, reject }) => {
    if (token) resolve(token)
    else reject(error)
  })
  failedQueue = []
}

/** refresh 응답을 레거시 키와 Zustand persist에 원자적으로 반영한다. */
export function applyRefreshedSession(data: LoginResponse): void {
  useAuthStore.getState().setAuth(data.user, data.access_token, data.refresh_token)
}

apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const originalRequest = error.config as InternalAxiosRequestConfig & { _retry?: boolean }
    if (!originalRequest || !error.response) {
      return Promise.reject(toApiError(error))
    }

    if (error.response.status !== 401 || originalRequest._retry) {
      return Promise.reject(toApiError(error))
    }

    // 가입 티켓 경로의 401은 티켓 만료다. refresh token 갱신·강제 로그아웃 대상이 아니다.
    if (usesRegistrationTicket(originalRequest.url)) {
      return Promise.reject(toApiError(error))
    }

    // /token/refresh 자체에서 401 → 무한루프 방지, 즉시 로그아웃
    if (originalRequest.url === '/token/refresh') {
      forceLogout()
      return Promise.reject(toApiError(error))
    }

    // 이미 갱신 중이면 큐에 대기
    if (isRefreshing) {
      return new Promise<string>((resolve, reject) => {
        failedQueue.push({ resolve, reject })
      }).then((token) => {
        originalRequest.headers.Authorization = `Bearer ${token}`
        return apiClient(originalRequest)
      })
    }

    originalRequest._retry = true
    isRefreshing = true

    try {
      const refreshToken = localStorage.getItem('refresh-token')
      if (!refreshToken) {
        throw new Error('No refresh token available')
      }

      const { data } = await apiClient.post('/token/refresh', {}, {
        headers: { Authorization: `Bearer ${refreshToken}` },
      })

      const { access_token } = data
      applyRefreshedSession(data)

      processQueue(null, access_token)

      originalRequest.headers.Authorization = `Bearer ${access_token}`
      return apiClient(originalRequest)
    } catch (refreshError) {
      const apiError = toApiError(refreshError)
      processQueue(apiError, null)
      forceLogout()
      return Promise.reject(apiError)
    } finally {
      isRefreshing = false
    }
  },
)

function forceLogout() {
  // 레거시 localStorage 키만 지우면 zustand persist('auth-storage')의 isAuthenticated/user/token은
  // 그대로 남아, 새로고침 시 무효 토큰으로 "반쯤 로그인된" 상태로 되돌아온다.
  // clearAuth()를 거쳐 스토어 상태와 persist 스냅샷까지 함께 폐기한다.
  useAuthStore.getState().clearAuth()
  window.location.href = '/login'
}

export default apiClient
