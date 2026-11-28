import type { AuthChangeEvent, Session } from '@supabase/supabase-js'
import { getSupabaseClient } from '@/lib/supabase'
import { apiRequest } from '@/services/api/client'
import type { UserProfile } from '@/services/api/types'

export const authService = {
  async login(email: string, password: string): Promise<Session> {
    const { data, error } = await getSupabaseClient().auth.signInWithPassword({ email, password })
    if (error || !data.session) throw new Error(error?.message || 'Sign-in did not return a session.')
    return data.session
  },
  async register(email: string, password: string, displayName?: string): Promise<Session | null> {
    const { data, error } = await getSupabaseClient().auth.signUp({
      email, password, options: { data: displayName ? { display_name: displayName } : {} },
    })
    if (error) throw new Error(error.message)
    return data.session
  },
  async logout(): Promise<void> {
    const { error } = await getSupabaseClient().auth.signOut()
    if (error) throw new Error(error.message)
  },
  async restoreSession(): Promise<Session | null> {
    const { data, error } = await getSupabaseClient().auth.getSession()
    if (error) throw new Error('Unable to restore the saved session.')
    return data.session
  },
  async getAccessToken(): Promise<string | null> {
    const session = await this.restoreSession()
    return session?.access_token ?? null
  },
  async getProfile(): Promise<UserProfile> {
    return apiRequest<UserProfile>('/auth/me')
  },
  onSessionChange(callback: (event: AuthChangeEvent, session: Session | null) => void) {
    return getSupabaseClient().auth.onAuthStateChange(callback).data.subscription
  },
}
