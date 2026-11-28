import { apiRequest } from '@/services/api/client'
import type { Page, WorkflowRun, WorkflowTask } from '@/services/api/types'

export const agentWorkflowsService = {
  start(product_ids: string[]) {
    return apiRequest<WorkflowRun>('/agents/replenishment-workflows', { method: 'POST', body: JSON.stringify({ product_ids }) })
  },
  get(workflowId: string) { return apiRequest<WorkflowRun>(`/agents/replenishment-workflows/${encodeURIComponent(workflowId)}`) },
  history(limit = 25, offset = 0) {
    return apiRequest<Page<WorkflowRun>>(`/agents/replenishment-workflows?limit=${limit}&offset=${offset}`)
  },
  tasks(workflowId: string) {
    return apiRequest<WorkflowTask[]>(`/agents/replenishment-workflows/${encodeURIComponent(workflowId)}/tasks`)
  },
}
