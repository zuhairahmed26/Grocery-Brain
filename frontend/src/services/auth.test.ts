import { beforeEach, describe, expect, it, vi } from 'vitest'

const { auth } = vi.hoisted(() => ({
  auth: {
    signInWithPassword: vi.fn(), signUp: vi.fn(), signOut: vi.fn(),
    getSession: vi.fn(), onAuthStateChange: vi.fn(),
  },
}))
vi.mock('@/lib/supabase', () => ({ getSupabaseClient: () => ({ auth }) }))

import { authService } from './auth'

describe('Supabase auth foundation', () => {
  beforeEach(() => vi.clearAllMocks())

  it('uses Supabase Auth for password login and restores access token', async () => {
    const session = { access_token: 'verified-user-jwt' } as never
    auth.signInWithPassword.mockResolvedValue({ data: { session }, error: null })
    auth.getSession.mockResolvedValue({ data: { session }, error: null })
    await expect(authService.login('user@example.test', 'password')).resolves.toBe(session)
    await expect(authService.getAccessToken()).resolves.toBe('verified-user-jwt')
    expect(auth.signInWithPassword).toHaveBeenCalledWith({ email: 'user@example.test', password: 'password' })
  })

  it('registers, signs out and subscribes to session changes through the SDK', async () => {
    const subscription = { unsubscribe: vi.fn() }
    auth.signUp.mockResolvedValue({ data: { session: null }, error: null })
    auth.signOut.mockResolvedValue({ error: null })
    auth.onAuthStateChange.mockReturnValue({ data: { subscription } })
    await expect(authService.register('new@example.test', 'password', 'New User')).resolves.toBeNull()
    await authService.logout()
    expect(authService.onSessionChange(vi.fn())).toBe(subscription)
  })

  it('reports expired or missing sessions as null', async () => {
    auth.getSession.mockResolvedValue({ data: { session: null }, error: null })
    await expect(authService.restoreSession()).resolves.toBeNull()
    await expect(authService.getAccessToken()).resolves.toBeNull()
  })
})
