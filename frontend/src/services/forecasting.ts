import { apiRequest } from '@/services/api/client'
import type { ForecastResponse } from '@/services/api/types'

export const forecastingService = {
  feasibility() { return apiRequest('/forecasts/feasibility') },
  calculate(productId: string) { return apiRequest<ForecastResponse>(`/forecasts/${encodeURIComponent(productId)}`) },
  calculateAndPersist(productId: string) {
    return apiRequest<ForecastResponse>(`/forecasts/${encodeURIComponent(productId)}`, { method: 'POST' })
  },
}
