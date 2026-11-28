import { apiRequest } from '@/services/api/client'
import type { StoreSettings } from '@/services/api/types'

export const settingsService = {
  get() { return apiRequest<StoreSettings | null>('/settings') },
  update(patch: Partial<StoreSettings>) { return apiRequest<StoreSettings>('/settings', { method: 'PATCH', body: JSON.stringify(patch) }) },
}
