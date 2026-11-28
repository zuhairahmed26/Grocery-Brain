import { apiRequest } from '@/services/api/client'
import type { PurchaseOrder, ReplenishmentRecommendation } from '@/services/api/types'

export const replenishmentService = {
  recommend(input: { product_id: string; predicted_demand?: number; lead_time_days?: number; safety_stock?: number }) {
    return apiRequest<ReplenishmentRecommendation>('/replenishment/recommendations', { method: 'POST', body: JSON.stringify(input) })
  },
  recommendations(status?: string) {
    const query = status ? `?recommendation_status=${encodeURIComponent(status)}` : ''
    return apiRequest<ReplenishmentRecommendation[]>(`/replenishment/recommendations${query}`)
  },
  purchaseOrders(status?: string) {
    const query = status ? `?order_status=${encodeURIComponent(status)}` : ''
    return apiRequest<PurchaseOrder[]>(`/replenishment/purchase-orders${query}`)
  },
  createDraft(recommendation_id: string) {
    return apiRequest('/replenishment/purchase-orders', { method: 'POST', body: JSON.stringify({ recommendation_id }) })
  },
  approve(orderId: string, reason?: string) {
    return apiRequest(`/replenishment/purchase-orders/${encodeURIComponent(orderId)}/approve`, { method: 'POST', body: JSON.stringify({ reason }) })
  },
  reject(orderId: string, reason?: string) {
    return apiRequest(`/replenishment/purchase-orders/${encodeURIComponent(orderId)}/reject`, { method: 'POST', body: JSON.stringify({ reason }) })
  },
  execute(orderId: string) {
    return apiRequest(`/replenishment/purchase-orders/${encodeURIComponent(orderId)}/execute`, { method: 'POST' })
  },
}
