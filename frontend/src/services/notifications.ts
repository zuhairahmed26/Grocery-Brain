import { apiRequest } from '@/services/api/client'
import type { Notification } from '@/services/api/types'

export const notificationsService = {
  list(unreadOnly = false) { return apiRequest<Notification[]>(`/notifications?unread_only=${unreadOnly}`) },
  markRead(id: string) { return apiRequest<Notification>(`/notifications/${encodeURIComponent(id)}/read`, { method: 'PATCH' }) },
}
