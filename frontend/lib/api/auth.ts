import apiClient from './client'
import type { DiscordAuthResult, DiscordCodeExchangeRequest, LoginResponse, User } from './types'

export const authApi = {
  /** Discord OAuth 코드를 교환하고 가입 상태를 받는다 */
  exchangeDiscordCode(data: DiscordCodeExchangeRequest) {
    return apiClient
      .post<DiscordAuthResult>('/auth/discord/exchange-code', data)
      .then((r) => r.data)
  },

  /** 리프레시 토큰으로 액세스 토큰 갱신 */
  refreshToken(refreshToken: string) {
    return apiClient
      .post<LoginResponse>('/token/refresh', {}, {
        headers: { Authorization: `Bearer ${refreshToken}` },
      })
      .then((r) => r.data)
  },

  /** 현재 DB 기준 사용자·역할·권한 재조회 */
  getCurrentUser() {
    return apiClient.get<User>('/auth/me').then((r) => r.data)
  },

  /** 로컬 인증 정보 삭제 */
  logout() {
    localStorage.removeItem('user-token')
    localStorage.removeItem('refresh-token')
    localStorage.removeItem('current-user')
  },
}
