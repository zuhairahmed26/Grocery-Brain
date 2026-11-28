import { beforeEach, describe, expect, it, vi } from 'vitest'

const { auth } = vi.hoisted(() => ({
  auth: {
    getSession: vi.fn(),
    refreshSession: vi.fn(),
  },
}))

vi.mock('@/lib/supabase', () => ({ getSupabaseClient: () => ({ auth }) }))

import { apiRequest } from './client'

describe('central API client', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    auth.getSession.mockResolvedValue({ data: { session: { access_token: 'user-jwt' } }, error: null })
    auth.refreshSession.mockResolvedValue({ data: { session: null }, error: null })
    vi.stubGlobal('fetch', vi.fn())
  })

  it('attaches the current user bearer token', async () => {
    vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify({ id: 1 }), { status: 200 }))
    await expect(apiRequest('/auth/me')).resolves.toEqual({ id: 1 })
    const request = vi.mocked(fetch).mock.calls[0]
    expect(new Headers(request[1]?.headers).get('Authorization')).toBe('Bearer user-jwt')
  })

  it('does not send authenticated requests without a session', async () => {
    auth.getSession.mockResolvedValue({ data: { session: null }, error: null })
    await expect(apiRequest('/auth/me')).rejects.toMatchObject({ status: 401 })
    expect(fetch).not.toHaveBeenCalled()
  })

  it('refreshes once after an expired access token', async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'expired' }), { status: 401 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ ok: true }), { status: 200 }))
    auth.refreshSession.mockResolvedValue({ data: { session: { access_token: 'refreshed-jwt' } }, error: null })
    await expect(apiRequest('/auth/me')).resolves.toEqual({ ok: true })
    expect(vi.mocked(fetch)).toHaveBeenCalledTimes(2)
    expect(new Headers(vi.mocked(fetch).mock.calls[1][1]?.headers).get('Authorization')).toBe('Bearer refreshed-jwt')
  })

  it('normalizes API errors without hiding status', async () => {
    vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify({ detail: 'Not permitted' }), { status: 403 }))
    await expect(apiRequest('/admin')).rejects.toMatchObject({ status: 403, message: 'Not permitted' })
  })

  it('normalizes network failures', async () => {
    vi.mocked(fetch).mockRejectedValue(new TypeError('socket error'))
    await expect(apiRequest('/health', {}, false)).rejects.toMatchObject({ status: 0, message: 'The backend could not be reached.' })
  })

  it('does not look up a session for a public request', async () => {
    vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify({ status: 'ok' }), { status: 200 }))
    await expect(apiRequest('/health', {}, false)).resolves.toEqual({ status: 'ok' })
    expect(auth.getSession).not.toHaveBeenCalled()
  })

  it('aborts requests after the configured timeout', async () => {
    vi.useFakeTimers()
    vi.mocked(fetch).mockImplementation((_input, init) => new Promise((_resolve, reject) => {
      init?.signal?.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')))
    }))
    const request = apiRequest('/slow', {}, false)
    const rejected = expect(request).rejects.toMatchObject({ status: 408, message: 'The request timed out. Please try again.' })
    await vi.advanceTimersByTimeAsync(15_000)
    await rejected
    vi.useRealTimers()
  })
})
