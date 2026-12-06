import { describe, expect, it, vi } from 'vitest'
import type { User } from '@/lib/api/types'

const storage = new Map<string, string>()
const localStorageStub = {
  getItem: (key: string) => storage.get(key) ?? null,
  setItem: (key: string, value: string) => storage.set(key, value),
  removeItem: (key: string) => storage.delete(key),
}
vi.stubGlobal('localStorage', localStorageStub)
vi.stubGlobal('window', { localStorage: localStorageStub })

describe('auth permission guards', () => {
  it('구버전 사용자 blob에 permissions가 없어도 권한 없음으로 안전하게 처리한다', async () => {
    const { userHasAnyPermission, userHasPermission } = await import('./auth-store')
    const legacyUser = {
      roles: ['user'],
    } as User

    expect(userHasPermission(legacyUser, 'approval:create')).toBe(false)
    expect(userHasAnyPermission(legacyUser, ['approval:read', 'approval:create'])).toBe(false)
  })

  it('admin 역할과 명시적으로 부여된 권한을 계속 허용한다', async () => {
    const { userHasAnyPermission, userHasPermission } = await import('./auth-store')
    const member = {
      roles: ['user'],
      permissions: ['approval:read'],
    } as User
    const admin = {
      roles: ['admin'],
    } as User

    expect(userHasPermission(member, 'approval:read')).toBe(true)
    expect(userHasAnyPermission(member, ['approval:create', 'approval:read'])).toBe(true)
    expect(userHasPermission(admin, 'anything')).toBe(true)
  })

  it('최신 사용자 조회 결과로 기존 권한 스냅샷을 완전히 교체한다', async () => {
    const { useAuthStore } = await import('./auth-store')
    const previousUser = {
      roles: ['user'],
      permissions: ['approval:read'],
    } as User
    const refreshedUser = {
      roles: ['user'],
      permissions: ['inquiry:read'],
    } as User

    useAuthStore.setState({ user: previousUser })
    useAuthStore.getState().updateUser(refreshedUser)

    expect(useAuthStore.getState().user).toBe(refreshedUser)
    expect(useAuthStore.getState().hasPermission('approval:read')).toBe(false)
    expect(useAuthStore.getState().hasPermission('inquiry:read')).toBe(true)
  })

  it('경로별 사용자 동기화가 끝나기 전에는 완료 상태를 재사용하지 않는다', async () => {
    const { useAuthStore } = await import('./auth-store')
    const refreshedUser = {
      roles: ['user'],
      permissions: ['approval:read'],
    } as User

    useAuthStore.getState().beginUserSync('/approval/inbox')
    expect(useAuthStore.getState()).toMatchObject({
      userSynced: false,
      userSyncedPathname: '/approval/inbox',
    })

    useAuthStore.getState().completeUserSync('/approval/inbox', refreshedUser)
    expect(useAuthStore.getState()).toMatchObject({
      user: refreshedUser,
      userSynced: true,
      userSyncedPathname: '/approval/inbox',
    })
    expect(useAuthStore.getState().lastUserSyncAt).toEqual(expect.any(Number))

    const persisted = JSON.parse(storage.get('auth-storage') ?? '{}') as {
      state?: Record<string, unknown>
    }
    expect(persisted.state).not.toHaveProperty('userSynced')
    expect(persisted.state).not.toHaveProperty('userSyncedPathname')
    expect(persisted.state).not.toHaveProperty('lastUserSyncAt')
  })
})
