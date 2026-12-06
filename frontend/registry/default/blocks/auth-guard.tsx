'use client'

import { useEffect, useState, type ReactNode } from 'react'
import { useRouter, usePathname } from 'next/navigation'
import { Loader2 } from 'lucide-react'
// 이 컴포넌트는 lib/stores/auth-store의 useAuthStore에 의존함
import { useAuthStore } from '@/lib/stores/auth-store'
import { PROTOTYPE_MODE } from '@/lib/config/prototype-mode'

interface AuthGuardProps {
  children: ReactNode
}

export function AuthGuard({ children }: AuthGuardProps) {
  const router = useRouter()
  const pathname = usePathname()
  const { isAuthenticated, user } = useAuthStore()
  const [isReady, setIsReady] = useState(false)

  useEffect(() => {
    if (PROTOTYPE_MODE) return
    // Zustand persist가 hydration 되기를 기다림
    const unsubscribe = useAuthStore.persist.onFinishHydration(() => {
      setIsReady(true)
    })

    // 이미 hydration이 끝난 경우
    if (useAuthStore.persist.hasHydrated()) {
      setIsReady(true)
    }

    return unsubscribe
  }, [])

  useEffect(() => {
    if (PROTOTYPE_MODE) return
    if (!isReady) return

    if (!isAuthenticated || !user) {
      router.replace(`/login?redirect=${encodeURIComponent(pathname)}`)
    }
  }, [isReady, isAuthenticated, user, router, pathname])

  // 프로토타입 모드: 인증 가드 우회, 즉시 children 렌더 (v0.app 프로토타이핑용)
  if (PROTOTYPE_MODE) {
    return <>{children}</>
  }

  if (!isReady) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
      </div>
    )
  }

  if (!isAuthenticated || !user) {
    return null
  }

  return <>{children}</>
}
