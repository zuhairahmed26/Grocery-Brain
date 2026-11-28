export type UserRole = 'admin' | 'manager' | 'staff'

export interface UserProfile {
  id: string
  email: string | null
  display_name?: string | null
  role: UserRole
}

export interface Product {
  id: string
  product_id: string
  product_name: string
  category?: string | null
  supplier_id?: string | null
  supplier_name?: string | null
  stock_quantity: number
  reorder_level: number
  reorder_quantity: number
  unit_price: number
  expiration_date?: string | null
  sales_volume: number
  inventory_turnover_rate: number
  status: 'Active' | 'Backordered' | 'Discontinued'
}

export interface DashboardMetrics {
  total_products: number
  inventory_value: number
  low_stock_products: number
  out_of_stock_products: number
  in_stock_products: number
  stock_availability_percent: number | null
  critical_stock_products: number | null
  expiry_risk_products: number | null
  expiry_risk_days: number | null
  pending_recommendations: number
  purchase_orders_by_status: Record<string, number>
  sales_metrics: { transactions: number; units_sold: number; revenue: number }
  comparison_available: boolean
  previous_period_sales_metrics: { transactions: number; units_sold: number; revenue: number } | null
  historical_comparison_limitation: string | null
}

export interface SalesTransactionLine {
  product_id: string
  product_name: string
  category: string | null
  quantity: number
  unit_price: number
  revenue: number
}

export interface SalesTransaction {
  transaction_id: string
  external_id: string | null
  sold_at: string
  units_sold: number
  revenue: number
  lines: SalesTransactionLine[]
}

export interface SalesAnalytics {
  units_sold: number
  revenue: number
  transactions: number
  daily_series: Array<{ date: string; units_sold: number; revenue: number }>
  product_summaries: Array<{ product_id: string; product_name: string; units_sold: number; revenue: number }>
  category_summaries: Array<{ category: string; units_sold: number; revenue: number }>
}

export interface ForecastResponse {
  forecast: {
    id?: string
    product_id: string
    predicted_demand: number
    horizon: string
    model_name: string
    metrics: Record<string, unknown>
    limitation?: string
  }
  evaluation: Record<string, unknown>
  persisted: boolean
}

export interface ReplenishmentRecommendation {
  id: string | null
  product_id: string
  current_stock: number
  reorder_level: number
  recommended_quantity: number
  estimated_cost: number
  reasoning: string[]
  predicted_demand: number | null
  safety_stock: number
  status: string
  requires_approval: true
  validation?: { valid: boolean; requires_approval: boolean; issues: string[] }
  created_at?: string
}

export interface PurchaseOrder {
  id: string
  recommendation_id: string
  status: 'pending_approval' | 'approved' | 'rejected' | 'executed'
  created_by: string
  approved_by: string | null
  executed_by: string | null
  created_at: string
  updated_at: string
  purchase_order_items: Array<{ product_id: string; quantity: number; unit_price: number }>
  replenishment_recommendations?: ReplenishmentRecommendation & { product_id: string }
}

export type WorkflowStatus = 'queued' | 'running' | 'succeeded' | 'blocked' | 'failed' | 'interrupted'
export interface WorkflowRun {
  workflow_id: string
  workflow_type: string
  status: WorkflowStatus
  created_at: string
  started_at: string | null
  finished_at: string | null
  updated_at: string | null
  last_completed_task: string | null
  result: Record<string, unknown> | null
  error: string | null
}

export interface WorkflowTask {
  id: string
  workflow_id: string
  task_key: string
  agent_name: string
  sequence_number: number
  status: string
  output: Record<string, unknown> | null
  failure: { message: string } | null
  started_at: string | null
  completed_at: string | null
  updated_at: string
}

export interface AuditEvent {
  id: string
  user_id: string | null
  event_type: string
  entity_type: string
  entity_id: string | null
  description: string
  metadata: Record<string, unknown>
  created_at: string
}

export interface Notification {
  id: string
  user_id: string
  event_type: string
  title: string
  body: string
  entity_type: string | null
  entity_id: string | null
  metadata: Record<string, unknown>
  read_at: string | null
  created_at: string
}

export interface StoreSettings {
  store_name: string | null
  currency_code: string | null
  timezone_name: string | null
  critical_stock_threshold: number | null
  expiry_warning_days: number | null
  safety_stock_units: number | null
  minimum_order_quantity: number | null
  approval_cost_threshold: number | null
}

export type ProductPatch = Partial<Pick<Product,
  'product_name' | 'category' | 'supplier_id' | 'supplier_name' | 'reorder_level' |
  'reorder_quantity' | 'unit_price' | 'expiration_date' | 'status'>>

export interface Page<T> {
  items: T[]
  limit: number
  offset: number
}
