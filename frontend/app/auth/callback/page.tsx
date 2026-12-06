'use client'

import { Suspense, useEffect, useRef } from 'react'
import { useRouter, useSearchParams } from 'next/navigation'
import { Loader2 } from 'lucide-react'
import { authApi } from '@/lib/api'
import { useAuthStore } from '@/lib/stores/auth-store'
import { clearRegistrationTicket, setRegistrationTicket } from '@/lib/registration-ticket'

function CallbackHandler() {
  const router = useRouter()
  const searchParams = useSearchParams()
  const setAuth = useAuthStore((s) => s.setAuth)
  const hasRun = useRef(false)

  useEffect(() => {
    if (hasRun.current) return
    hasRun.current = true

    const code = searchParams.get('code')
    const redirectPath = localStorage.getItem('redirectPath') || '/dashboard'
    localStorage.removeItem('redirectPath')

    if (!code) {
      router.replace('/login?error=no_discord_code')
      return
    }

    authApi
      .exchangeDiscordCode({ code })
      .then((result) => {
        // 가입 완료자만 서비스 세션을 받는다. 나머지는 가입 티켓으로 가입 흐름을 잇는다.
        if (result.state === 'REGISTERED' && result.access_token && result.refresh_token && result.user) {
          clearRegistrationTicket()
          setAuth(result.user, result.access_token, result.refresh_token)
          router.replace(redirectPath)
          return
        }

        if (!result.registration_ticket) {
          router.replace('/login?error=discord_exchange_failed')
          return
        }

        setRegistrationTicket(result.registration_ticket)
        router.replace(result.state === 'APPLICANT' ? '/registration/status' : '/apply')
      })
      .catch(() => {
        router.replace('/login?error=discord_exchange_failed')
      })
  }, [searchParams, router, setAuth])

  return null
}

function LoadingSpinner() {
  return (
    <div className="flex min-h-screen items-center justify-center">
      <div className="flex flex-col items-center gap-4">
        <Loader2 className="h-10 w-10 animate-spin text-muted-foreground" />
        <p className="text-lg text-muted-foreground">로그인 처리 중...</p>
      </div>
    </div>
  )
}

export default function AuthCallbackPage() {
  return (
    <Suspense fallback={<LoadingSpinner />}>
      <LoadingSpinner />
      <CallbackHandler />
    </Suspense>
  )
}
