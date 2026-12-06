"use client"

import { useEffect, type ReactNode } from "react"
import { useRouter } from "next/navigation"
import { resolveAccessGuardState } from "@/lib/auth/access-guard"
import { useApprovalAccess } from "@/lib/hooks/use-approval-access"
import { useCurrentUserSnapshotReady } from "@/lib/hooks/use-current-user-sync"

interface ApprovalAccessGuardProps {
  children: ReactNode
}

/**
 * 전자결재 모듈 진입 가드 (defense-in-depth)
 *
 * 진입점 미노출이 1차 통제이며, 본 가드는 권한 없는 사용자가 URL로
 * `/approval/*`에 직접 접근하는 경우를 방어한다. approval:* 권한이 하나도
 * 없으면 대시보드로 돌려보낸다.
 *
 * AuthGuard(AppLayout) 하위에서 렌더되므로 인증/스토어 하이드레이션은 이미 보장된다.
 */
export function ApprovalAccessGuard({ children }: ApprovalAccessGuardProps) {
  const router = useRouter()
  const { canUse } = useApprovalAccess()
  const userSnapshotReady = useCurrentUserSnapshotReady()
  const guardState = resolveAccessGuardState(canUse, userSnapshotReady)

  useEffect(() => {
    if (guardState === "deny") {
      router.replace("/dashboard")
    }
  }, [guardState, router])

  if (guardState !== "allow") return null
  return <>{children}</>
}
