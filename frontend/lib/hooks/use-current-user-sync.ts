'use client'

import { useEffect } from 'react'
import { usePathname, useRouter } from 'next/navigation'
import { authApi } from '@/lib/api/auth'
import { apiErrorStatus } from '@/lib/api/errors'
import { PROTOTYPE_MODE } from '@/lib/config/prototype-mode'
import { useAuthStore } from '@/lib/stores/auth-store'

export const CURRENT_USER_SYNC_STALE_MS = 60_000

let currentUserRequest: ReturnType<typeof authApi.getCurrentUser> | null = null

/** 마지막 정상 조회가 유효한 동안에는 경로 이동만으로 서버를 다시 호출하지 않는다. */
export function shouldRefreshCurrentUser(
  lastUserSyncAt: number | null,
  now = Date.now(),
): boolean {
  return lastUserSyncAt === null || now - lastUserSyncAt >= CURRENT_USER_SYNC_STALE_MS
}

/** 현재 사용자 조회에서 이 응답은 일시 장애가 아니라 세션 폐기 대상으로 본다. */
export function isCurrentUserSessionInvalid(error: unknown): boolean {
  const status = apiErrorStatus(error)
  return status === 400 || status === 403
}

function requestCurrentUser() {
  currentUserRequest ??= authApi.getCurrentUser().finally(() => {
    currentUserRequest = null
  })
  return currentUserRequest
}

/**
 * 인증 화면 진입 시 DB의 최신 역할/권한을 권한 게이트가 읽는 Zustand에 반영한다.
 * 정상 조회 후 60초 동안은 경로 이동 시 캐시를 재사용하고, 탭 포커스 복귀 시 만료 여부를 다시 확인한다.
 * 비활성·접근 거부 응답은 세션을 폐기하며 네트워크·5xx 실패만 기존 세션을 유지한다.
 */
export function useCurrentUserSync(): void {
  const pathname = usePathname()
  const router = useRouter()
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated)

  useEffect(() => {
    if (PROTOTYPE_MODE || !isAuthenticated) return

    let active = true

    const syncCurrentUser = () => {
      const auth = useAuthStore.getState()
      if (!auth.isAuthenticated) return

      if (!shouldRefreshCurrentUser(auth.lastUserSyncAt)) {
        auth.completeUserSync(pathname)
        return
      }

      auth.beginUserSync(pathname)
      void requestCurrentUser()
        .then((user) => {
          if (active) useAuthStore.getState().completeUserSync(pathname, user)
        })
        .catch((error: unknown) => {
          if (!active) return

          if (isCurrentUserSessionInvalid(error)) {
            useAuthStore.getState().clearAuth()
            router.replace('/login')
            return
          }

          // 네트워크·5xx 실패는 기존 인증 스냅샷을 유지하되 권한 가드 대기는 끝낸다.
          useAuthStore.getState().completeUserSync(pathname)
        })
    }

    syncCurrentUser()
    window.addEventListener('focus', syncCurrentUser)

    return () => {
      active = false
      window.removeEventListener('focus', syncCurrentUser)
    }
  }, [isAuthenticated, pathname, router])
}

/** 현재 경로에서 최신 사용자 스냅샷 조회가 끝났는지 반환한다. */
export function useCurrentUserSnapshotReady(): boolean {
  const pathname = usePathname()
  const userSynced = useAuthStore((state) => state.userSynced)
  const userSyncedPathname = useAuthStore((state) => state.userSyncedPathname)

  return PROTOTYPE_MODE || (userSynced && userSyncedPathname === pathname)
}
