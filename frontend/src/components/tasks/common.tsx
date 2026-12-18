import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api, type Entity, type Page } from '../../api'
import { StatusChip, type Tone } from '../ui/StatusChip'

export const ACTIVE = ['open', 'in_progress', 'suspended']
export const STATE_TONE: Record<string, Tone> = {
  open: 'info', in_progress: 'info', suspended: 'neutral', completed: 'warn', verified: 'ok', cancelled: 'neutral',
}

export function todayIso(): string {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

export function isOverdue(a: Entity): boolean {
  const due = a.fields?.due_date as string | null
  return !!due && due < todayIso() && ACTIVE.includes(a.fields?.status as string)
}

/** Azioni (fino a 200) con filtri qualsiasi della API; usato da kanban e calendario. */
export function useActions(path: string, query: string) {
  return useQuery({
    queryKey: ['entities', 'action', 'board', query],
    queryFn: () => api<Page<Entity>>(`${path}/?page_size=200&${query}`),
  })
}

export function StateChip({ state, size = 'sm' }: { state: string; size?: 'sm' | 'md' }) {
  const { t } = useTranslation()
  return <StatusChip tone={STATE_TONE[state] ?? 'neutral'} size={size}>{t(`states.action.${state}`, { defaultValue: state })}</StatusChip>
}

export function OverdueChip() {
  const { t } = useTranslation()
  return <StatusChip tone="critical" size="sm">{t('tasks.overdue')}</StatusChip>
}
