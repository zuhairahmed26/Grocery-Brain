import { getSupabaseClient } from '@/lib/supabase'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1').replace(/\/$/, '')
const REQUEST_TIMEOUT_MS = 15_000

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code?: string,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

async function accessToken(): Promise<string | undefined> {
  const { data, error } = await getSupabaseClient().auth.getSession()
  if (error) throw new ApiError('Unable to restore the authenticated session.', 401)
  return data.session?.access_token
}

export async function apiRequest<T>(path: string, init: RequestInit = {}, authenticated = true): Promise<T> {
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS)
  const relayAbort = () => controller.abort(init.signal?.reason)
  if (init.signal?.aborted) relayAbort()
  else init.signal?.addEventListener('abort', relayAbort, { once: true })

  try {
    let token = authenticated ? await accessToken() : undefined
    if (authenticated && !token) throw new ApiError('Sign in is required to access this resource.', 401)
    for (let attempt = 0; attempt < 2; attempt += 1) {
      const headers = new Headers(init.headers)
      if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
      if (token) headers.set('Authorization', `Bearer ${token}`)
      const response = await fetch(`${API_BASE_URL}${path.startsWith('/') ? path : `/${path}`}`, {
        ...init, headers, signal: controller.signal,
      })
      if (response.status === 204) return undefined as T
      const payload = await response.json().catch(() => null)
      if (response.status === 401 && authenticated && attempt === 0) {
        const { data } = await getSupabaseClient().auth.refreshSession().catch(() => ({ data: { session: null } }))
        if (data.session?.access_token && data.session.access_token !== token) {
          token = data.session.access_token
          continue
        }
      }
      if (!response.ok) {
        const detail = typeof payload?.detail === 'string' ? payload.detail : `Request failed (${response.status}).`
        throw new ApiError(detail, response.status)
      }
      return payload as T
    }
    throw new ApiError('Your session expired. Sign in again to continue.', 401)
  } catch (error) {
    if (error instanceof ApiError) throw error
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new ApiError('The request timed out. Please try again.', 408)
    }
    throw new ApiError('The backend could not be reached.', 0)
  } finally {
    clearTimeout(timeout)
    init.signal?.removeEventListener('abort', relayAbort)
  }
}

export const apiBaseUrl = API_BASE_URL
