import { apiRequest } from '@/services/api/client'

export interface InventoryAvailability {
  product_id: string
  available: number
  reorder_level: number
  below_reorder_level: boolean
  status: string
}

export const inventoryService = {
  availability(productId: string) {
    return apiRequest<InventoryAvailability>(`/inventory/${encodeURIComponent(productId)}/availability`)
  },
  recordMovement(productId: string, input: { quantity_delta: number; movement_type: 'receipt' | 'adjustment' | 'return' | 'write_off'; reference?: string }) {
    return apiRequest(`/inventory/${encodeURIComponent(productId)}/movements`, { method: 'POST', body: JSON.stringify(input) })
  },
}
