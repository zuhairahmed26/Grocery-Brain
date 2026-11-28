import { apiRequest } from '@/services/api/client'
import type { DashboardMetrics } from '@/services/api/types'

export const dashboardService = {
  metrics(filters: { expiry_days?: number; start?: string; end?: string } = {}) {
    const values = Object.entries(filters).filter(([, value]) => value !== undefined)
    const query = values.length ? `?${new URLSearchParams(values.map(([key, value]) => [key, String(value)]))}` : ''
    return apiRequest<DashboardMetrics>(`/dashboard/metrics${query}`)
  },
}
