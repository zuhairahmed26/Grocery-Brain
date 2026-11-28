import type { Product as ApiProduct, ReplenishmentRecommendation, PurchaseOrder } from '@/services/api/types'

export interface ScreenProduct {
  id: string
  apiId: string
  name: string
  category: string
  supplier: string
  stock: number
  reorder: number
  qty: number
  price: number
  demand: number
  status: string
  expiry: number
  expirationDate: string | null
  turnover: number
}

export function adaptScreenProduct(product: ApiProduct): ScreenProduct {
  const expiry = product.expiration_date
    ? Math.ceil((Date.parse(product.expiration_date) - Date.now()) / 86_400_000)
    : Number.POSITIVE_INFINITY
  const status = product.status === 'Discontinued'
    ? 'Discontinued'
    : product.status === 'Backordered'
      ? 'Backordered'
      : product.stock_quantity === 0
        ? 'Out of stock'
        : product.stock_quantity <= product.reorder_level
          ? 'Low stock'
          : 'Healthy'
  return {
    id: product.product_id,
    apiId: product.id,
    name: product.product_name,
    category: product.category || 'Uncategorized',
    supplier: product.supplier_name || '',
    stock: product.stock_quantity,
    reorder: product.reorder_level,
    qty: product.reorder_quantity,
    price: product.unit_price,
    demand: product.sales_volume,
    status,
    expiry,
    expirationDate: product.expiration_date ?? null,
    turnover: product.inventory_turnover_rate,
  }
}

export function adaptRecommendation(
  recommendation: ReplenishmentRecommendation,
  product: ScreenProduct | undefined,
): ScreenProduct | null {
  if (!product) return null
  return {
    ...product,
    stock: recommendation.current_stock,
    reorder: recommendation.reorder_level,
    qty: recommendation.recommended_quantity,
    demand: recommendation.predicted_demand ?? product.demand,
  }
}

export function recommendationOrderStates(orders: PurchaseOrder[], recommendations: ReplenishmentRecommendation[]) {
  const recommendationToProduct = new Map(recommendations.map(item => [item.id, item.product_id]))
  return Object.fromEntries(orders.flatMap(order => {
    const productId = order.replenishment_recommendations?.product_id ?? recommendationToProduct.get(order.recommendation_id)
    if (!productId) return []
    const label = ({ pending_approval: 'Pending approval', approved: 'Approved', rejected: 'Rejected', executed: 'Executed' } as const)[order.status]
    return [[productId, label]]
  })) as Record<string, string>
}
