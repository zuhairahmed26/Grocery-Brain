import { createClient, type SupabaseClient } from '@supabase/supabase-js'

let client: SupabaseClient | undefined

export function getSupabaseClient(): SupabaseClient {
  if (client) return client

  const url = import.meta.env.VITE_SUPABASE_URL
  const publishableKey = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY
  if (!url || !publishableKey) {
    throw new Error('Supabase URL and publishable key are required in frontend environment configuration.')
  }
  if (publishableKey.startsWith('sb_secret_') || publishableKey.toLowerCase().includes('service_role')) {
    throw new Error('A public Supabase publishable key is required in the browser.')
  }

  client = createClient(url, publishableKey, {
    auth: { autoRefreshToken: true, persistSession: true, detectSessionInUrl: true },
  })
  return client
}
