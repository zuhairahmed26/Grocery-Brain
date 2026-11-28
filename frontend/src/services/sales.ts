import { apiRequest } from '@/services/api/client'
import type { Page, SalesAnalytics, SalesTransaction } from '@/services/api/types'

export interface SalesFilters { start?: string; end?: string; product_id?: string; category_id?: string; limit?: number; offset?: number }
const query = (values: object) => {
  const params = new URLSearchParams()
  Object.entries(values as Record<string, unknown>)
    .filter(([, value]) => value !== undefined && value !== '')
    .sort(([left], [right]) => left.localeCompare(right))
    .forEach(([key, value]) => params.set(key, String(value)))
  return params.toString()
}

export const salesService = {
  listTransactions(filters: SalesFilters = {}) {
    const { limit = 100, offset = 0, ...other } = filters
    return apiRequest<Page<SalesTransaction>>(`/sales/transactions?${query({ ...other, limit, offset })}`)
  },
  analytics(filters: Pick<SalesFilters, 'start' | 'end'> = {}) {
    return apiRequest<SalesAnalytics>(`/sales/analytics?${query(filters)}`)
  },
  productAnalysis(productId: string, start?: string, end?: string) {
    return apiRequest(`/sales/${encodeURIComponent(productId)}/analysis?${query({ start, end })}`)
  },
  record(input: { sold_at: string; external_id?: string; lines: Array<{ product_id: string; quantity: number; unit_price: number }> }) {
    return apiRequest('/sales', { method: 'POST', body: JSON.stringify(input) })
  },
}
