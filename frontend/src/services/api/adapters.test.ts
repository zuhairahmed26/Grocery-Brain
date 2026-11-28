import { describe, expect, it } from 'vitest'
import { adaptRecommendation, adaptScreenProduct, recommendationOrderStates } from './adapters'
import type { Product, PurchaseOrder, ReplenishmentRecommendation } from './types'

const product: Product = {
  id: 'db-product-id', product_id: 'SKU-12', product_name: 'Apples', category: 'Produce',
  supplier_id: null, supplier_name: 'Local Farms', stock_quantity: 4, reorder_level: 5,
  reorder_quantity: 12, unit_price: 2.5, expiration_date: null, sales_volume: 40,
  inventory_turnover_rate: 3, status: 'Active',
}

const recommendation: ReplenishmentRecommendation = {
  id: 'rec-1', product_id: 'db-product-id', current_stock: 4, reorder_level: 5,
  recommended_quantity: 12, estimated_cost: 30, reasoning: ['Below threshold'],
  predicted_demand: null, safety_stock: 0, status: 'validated', requires_approval: true,
}

describe('API data adapters', () => {
  it('preserves API identity and derives stock status from actual quantities', () => {
    const adapted = adaptScreenProduct(product)
    expect(adapted.id).toBe('SKU-12')
    expect(adapted.apiId).toBe('db-product-id')
    expect(adapted.stock).toBe(4)
    expect(adapted.status).toBe('Low stock')
  })

  it('preserves missing expiry as unavailable', () => {
    expect(adaptScreenProduct(product).expirationDate).toBeNull()
  })

  it('maps purchase-order status using its recommendation relation', () => {
    const order = {
      id: 'po-1', recommendation_id: 'rec-1', status: 'pending_approval', created_by: 'user-1',
      approved_by: null, executed_by: null, created_at: '', updated_at: '', purchase_order_items: [],
    } satisfies PurchaseOrder
    expect(recommendationOrderStates([order], [recommendation])).toEqual({ 'db-product-id': 'Pending approval' })
  })

  it('does not invent a product when a recommendation has no matched product', () => {
    expect(adaptRecommendation({ ...recommendation, product_id: 'missing' }, undefined)).toBeNull()
  })
})
