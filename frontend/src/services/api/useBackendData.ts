import { useCallback, useEffect, useState } from 'react'
import { auditService } from '@/services/audit'
import { dashboardService } from '@/services/dashboard'
import { notificationsService } from '@/services/notifications'
import { productsService } from '@/services/products'
import { replenishmentService } from '@/services/replenishment'
import { salesService } from '@/services/sales'
import { settingsService } from '@/services/settings'
import { agentWorkflowsService } from '@/services/agentWorkflows'
import { adaptScreenProduct, recommendationOrderStates, type ScreenProduct } from '@/services/api/adapters'
import type { AuditEvent, DashboardMetrics, Notification, PurchaseOrder, ReplenishmentRecommendation, SalesAnalytics, SalesTransaction, StoreSettings, WorkflowRun } from '@/services/api/types'
import type { UserRole } from '@/services/api/types'

export interface BackendData {
  products: ScreenProduct[]
  metrics: DashboardMetrics | null
  sales: SalesAnalytics | null
  transactions: SalesTransaction[]
  recommendations: ReplenishmentRecommendation[]
  purchaseOrders: PurchaseOrder[]
  orderStates: Record<string, string>
  auditEvents: AuditEvent[]
  notifications: Notification[]
  settings: StoreSettings | null
  workflows: WorkflowRun[]
  errors: Partial<Record<'products' | 'dashboard' | 'sales' | 'recommendations' | 'orders' | 'audit' | 'notifications' | 'settings' | 'workflows', Error>>
  reload: () => Promise<void>
}

export function useBackendData(enabled: boolean, role?: UserRole, rangeDays = 7, userId?: string, transactionOffset = 0): BackendData {
  const [products, setProducts] = useState<ScreenProduct[]>([])
  const [metrics, setMetrics] = useState<DashboardMetrics | null>(null)
  const [sales, setSales] = useState<SalesAnalytics | null>(null)
  const [transactions, setTransactions] = useState<SalesTransaction[]>([])
  const [recommendations, setRecommendations] = useState<ReplenishmentRecommendation[]>([])
  const [purchaseOrders, setPurchaseOrders] = useState<PurchaseOrder[]>([])
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([])
  const [notifications, setNotifications] = useState<Notification[]>([])
  const [settings, setSettings] = useState<StoreSettings | null>(null)
  const [workflows, setWorkflows] = useState<WorkflowRun[]>([])
  const [errors, setErrors] = useState<BackendData['errors']>({})

  const reload = useCallback(async () => {
    if (!enabled) return
    const end = new Date()
    const start = new Date(end.getTime() - (rangeDays - 1) * 86_400_000)
    const date = (value: Date) => value.toISOString().slice(0, 10)
    const range = { start: date(start), end: date(end) }
    const nextErrors: BackendData['errors'] = {}
    const fetchInto = async <T,>(key: keyof BackendData['errors'], operation: () => Promise<T>, set: (value: T) => void) => {
      try { set(await operation()) }
      catch (error) { nextErrors[key] = error instanceof Error ? error : new Error('Backend request failed') }
    }
    await Promise.all([
      fetchInto('products', async () => {
        const all = [] as Awaited<ReturnType<typeof productsService.list>>['items']
        let offset = 0
        while (true) {
          const page = await productsService.list(500, offset)
          all.push(...page.items)
          if (page.items.length < page.limit) break
          offset += page.items.length
        }
        return all.map(adaptScreenProduct)
      }, setProducts),
      fetchInto('dashboard', () => dashboardService.metrics(range), setMetrics),
      fetchInto('sales', async () => { const [analytics, page] = await Promise.all([salesService.analytics(range), salesService.listTransactions({ ...range, limit: 100, offset: transactionOffset })]); setTransactions(page.items); return analytics }, setSales),
      fetchInto('recommendations', () => replenishmentService.recommendations(), setRecommendations),
      fetchInto('orders', () => replenishmentService.purchaseOrders(), setPurchaseOrders),
      ...(role === 'admin' || role === 'manager' ? [fetchInto('audit', () => auditService.list({ limit: 100 }), setAuditEvents)] : []),
      fetchInto('notifications', () => notificationsService.list(), setNotifications),
      fetchInto('settings', () => settingsService.get(), setSettings),
      fetchInto('workflows', async () => (await agentWorkflowsService.history(100)).items, setWorkflows),
    ])
    setErrors(nextErrors)
  }, [enabled, role, rangeDays, transactionOffset])

  useEffect(() => {
    setProducts([]); setMetrics(null); setSales(null); setTransactions([])
    setRecommendations([]); setPurchaseOrders([]); setAuditEvents([])
    setNotifications([]); setSettings(null); setWorkflows([]); setErrors({})
  }, [enabled, userId])
  useEffect(() => { void reload() }, [reload, userId])
  return {
    products, metrics, sales, transactions, recommendations, purchaseOrders,
    orderStates: recommendationOrderStates(purchaseOrders, recommendations),
    auditEvents, notifications, settings, workflows, errors, reload,
  }
}
