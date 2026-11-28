import { apiRequest } from '@/services/api/client'
import type { AuditEvent } from '@/services/api/types'

export interface AuditFilters { limit?: number; offset?: number; event_type?: string; start?: string; end?: string }
export const auditService = {
  list(filters: AuditFilters = {}) {
    const query = new URLSearchParams(Object.entries(filters).filter(([, value]) => value !== undefined).map(([key, value]) => [key, String(value)]))
    return apiRequest<AuditEvent[]>(`/audit-events?${query}`)
  },
}
