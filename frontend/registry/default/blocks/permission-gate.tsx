'use client'

import type { ReactNode } from 'react'
// 이 컴포넌트는 lib/stores/auth-store의 useAuthStore에 의존함
import { resolveAccessGuardState } from '@/lib/auth/access-guard'
import { useCurrentUserSnapshotReady } from '@/lib/hooks/use-current-user-sync'
import { useAuthStore } from '@/lib/stores/auth-store'

interface PermissionGateProps {
  /** 필요한 권한 (하나라도 보유 시 통과) */
  permissions: string[]
  /** 권한이 없을 때 표시할 fallback */
  fallback?: ReactNode
  children: ReactNode
}

export function PermissionGate({ permissions, fallback = null, children }: PermissionGateProps) {
  const hasAnyPermission = useAuthStore((s) => s.hasAnyPermission(permissions))
  const userSnapshotReady = useCurrentUserSnapshotReady()
  const guardState = resolveAccessGuardState(hasAnyPermission, userSnapshotReady)

  if (guardState === 'wait') return null
  if (guardState === 'deny') return <>{fallback}</>
  return <>{children}</>
}
