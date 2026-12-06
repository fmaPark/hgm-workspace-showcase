'use client'

import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { User } from '@/lib/api/types'
import { PROTOTYPE_MODE, MOCK_USER } from '@/lib/config/prototype-mode'

interface AuthState {
  user: User | null
  token: string | null
  refreshToken: string | null
  isAuthenticated: boolean
  /** 현재 경로에서 최신 사용자 스냅샷 조회가 끝났는지 여부 (persist하지 않음) */
  userSynced: boolean
  /** userSynced가 가리키는 경로. 이전 경로의 완료 상태 재사용을 막는다. */
  userSyncedPathname: string | null
  /** 마지막으로 서버에서 사용자 스냅샷을 정상 조회한 시각 (persist하지 않음) */
  lastUserSyncAt: number | null

  setAuth: (user: User, token: string, refreshToken: string) => void
  updateUser: (user: User) => void
  beginUserSync: (pathname: string) => void
  completeUserSync: (pathname: string, user?: User) => void
  clearAuth: () => void
  hasPermission: (permission: string) => boolean
  hasAnyPermission: (permissions: string[]) => boolean
}

export function userHasPermission(user: User | null, permission: string): boolean {
  if (!user) return false
  if (user.roles?.includes('admin')) return true
  return user.permissions?.includes(permission) ?? false
}

export function userHasAnyPermission(user: User | null, permissions: string[]): boolean {
  if (!user) return false
  if (user.roles?.includes('admin')) return true
  const granted = user.permissions ?? []
  return permissions.some((permission) => granted.includes(permission))
}

type PersistedAuthState = Pick<AuthState, 'user' | 'token' | 'refreshToken' | 'isAuthenticated'>

// persist storage 스키마를 바꿀 때마다 올려서 배포 시 오래된(구버전) 인증 blob을 자동 폐기한다.
const AUTH_STORAGE_VERSION = 1

const EMPTY_PERSISTED_STATE: PersistedAuthState = {
  user: null,
  token: null,
  refreshToken: null,
  isAuthenticated: false,
}

// Axios interceptor(lib/api/client.ts)가 직접 참조하는 레거시 키.
// clearAuth()와 persist migrate() 양쪽에서 반드시 함께 지워야
// zustand 상태만 비워지고 이 키들은 남아 요청에 재사용되는 걸 막을 수 있다.
function clearLegacyAuthStorage() {
  localStorage.removeItem('user-token')
  localStorage.removeItem('refresh-token')
  localStorage.removeItem('current-user')
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      // 프로토타입 모드: 모든 권한을 가진 목 유저로 초기 시드 (v0.app 프로토타이핑용)
      user: PROTOTYPE_MODE ? MOCK_USER : null,
      token: PROTOTYPE_MODE ? 'prototype-token' : null,
      refreshToken: PROTOTYPE_MODE ? 'prototype-refresh-token' : null,
      isAuthenticated: PROTOTYPE_MODE,
      userSynced: PROTOTYPE_MODE,
      userSyncedPathname: null,
      lastUserSyncAt: PROTOTYPE_MODE ? Date.now() : null,

      setAuth: (user, token, refreshToken) => {
        localStorage.setItem('user-token', token)
        localStorage.setItem('refresh-token', refreshToken)
        localStorage.setItem('current-user', JSON.stringify(user))
        set({
          user,
          token,
          refreshToken,
          isAuthenticated: true,
          lastUserSyncAt: Date.now(),
        })
      },

      updateUser: (user) => {
        localStorage.setItem('current-user', JSON.stringify(user))
        set({ user })
      },

      beginUserSync: (pathname) => {
        set({ userSynced: false, userSyncedPathname: pathname })
      },

      completeUserSync: (pathname, user) => {
        if (user) localStorage.setItem('current-user', JSON.stringify(user))
        set({
          ...(user ? { user } : {}),
          ...(user ? { lastUserSyncAt: Date.now() } : {}),
          userSynced: true,
          userSyncedPathname: pathname,
        })
      },

      clearAuth: () => {
        clearLegacyAuthStorage()
        set({
          user: null,
          token: null,
          refreshToken: null,
          isAuthenticated: false,
          userSynced: false,
          userSyncedPathname: null,
          lastUserSyncAt: null,
        })
      },

      hasPermission: (permission) => {
        return userHasPermission(get().user, permission)
      },

      hasAnyPermission: (permissions) => {
        return userHasAnyPermission(get().user, permissions)
      },
    }),
    {
      name: 'auth-storage',
      version: AUTH_STORAGE_VERSION,
      partialize: (state) => ({
        user: state.user,
        token: state.token,
        refreshToken: state.refreshToken,
        isAuthenticated: state.isAuthenticated,
      }),
      // 버전이 안 맞으면(스키마 변경 배포 등) 오래된 blob을 신뢰하지 않고 로그아웃 상태로 폐기
      migrate: (persistedState, version) => {
        if (version !== AUTH_STORAGE_VERSION) {
          clearLegacyAuthStorage()
          return EMPTY_PERSISTED_STATE
        }
        return persistedState as PersistedAuthState
      },
      // 프로토타입 모드에서는 localStorage(빈/오래된 인증 상태)로 시드된 목 유저를 덮어쓰지 않음
      merge: (persistedState, currentState) => {
        if (PROTOTYPE_MODE) return currentState
        return { ...currentState, ...(persistedState as Partial<AuthState>) }
      },
    },
  ),
)
