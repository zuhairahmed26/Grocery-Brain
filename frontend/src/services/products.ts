import { apiRequest } from '@/services/api/client'
import type { Page, Product, ProductPatch } from '@/services/api/types'

type ProductRow = Product & { categories?: { name: string } | null }

export function adaptProduct(row: ProductRow): Product {
  const { categories, ...product } = row
  return { ...product, category: product.category ?? categories?.name ?? null }
}

export const productsService = {
  async list(limit = 100, offset = 0): Promise<Page<Product>> {
    const rows = await apiRequest<ProductRow[]>(`/products?limit=${limit}&offset=${offset}`)
    return { items: rows.map(adaptProduct), limit, offset }
  },
  async get(productId: string): Promise<Product> {
    return adaptProduct(await apiRequest<ProductRow>(`/products/${encodeURIComponent(productId)}`))
  },
  create(input: Omit<Product, 'id'>) {
    return apiRequest<Product>('/products', { method: 'POST', body: JSON.stringify(input) })
  },
  update(productId: string, input: ProductPatch) {
    return apiRequest<Product>(`/products/${encodeURIComponent(productId)}`, { method: 'PATCH', body: JSON.stringify(input) })
  },
}
