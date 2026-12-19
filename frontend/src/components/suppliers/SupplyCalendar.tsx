import { ActionIcon, Group, Loader, Text, UnstyledButton } from '@mantine/core'
import { IconChevronLeft, IconChevronRight } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { api } from '../../api'

interface Ev { id: string; code: string; name: string; date: string; kind: 'planned' | 'due'; overdue: boolean; status: string }
const pad = (n: number) => String(n).padStart(2, '0')
const iso = (y: number, m: number, d: number) => `${y}-${pad(m + 1)}-${pad(d)}`
const MAX = 3

/** Calendario mensile degli assessment: programmati (data prevista) e in scadenza. */
export function SupplyCalendar() {
  const { t, i18n } = useTranslation()
  const navigate = useNavigate()
  const now = new Date()
  const [ym, setYm] = useState({ y: now.getFullYear(), m: now.getMonth() })
  const last = new Date(ym.y, ym.m + 1, 0).getDate()
  const q = useQuery({ queryKey: ['supply-cal', ym.y, ym.m], queryFn: () => api<{ events: Ev[] }>(`/suppliers/calendar/?from=${iso(ym.y, ym.m, 1)}&to=${iso(ym.y, ym.m, last)}`) })
  const lang = i18n.resolvedLanguage
  const lead = (new Date(ym.y, ym.m, 1).getDay() + 6) % 7
  const byDay = new Map<string, Ev[]>()
  for (const e of q.data?.events ?? []) byDay.set(e.date, [...(byDay.get(e.date) ?? []), e])
  const shift = (d: number) => setYm((c) => { const n = new Date(c.y, c.m + d, 1); return { y: n.getFullYear(), m: n.getMonth() } })
  const title = new Date(ym.y, ym.m, 1).toLocaleDateString(lang, { month: 'long', year: 'numeric' })
  const weekdays = Array.from({ length: 7 }, (_, i) => new Date(2024, 0, 1 + i).toLocaleDateString(lang, { weekday: 'short' }))
  const today = iso(now.getFullYear(), now.getMonth(), now.getDate())
  const open = (id: string) => navigate(`/suppliers/assessments?open=${id}`)
  return (
    <div>
      <Group justify="space-between" mb="sm">
        <Group gap={4}>
          <ActionIcon variant="default" aria-label={t('tasks.prevMonth')} onClick={() => shift(-1)}><IconChevronLeft size={16} /></ActionIcon>
          <ActionIcon variant="default" aria-label={t('tasks.nextMonth')} onClick={() => shift(1)}><IconChevronRight size={16} /></ActionIcon>
          <Text fw={600} tt="capitalize" ml="xs" aria-live="polite">{title}</Text>
        </Group>
        {q.isFetching && <Loader size="xs" />}
      </Group>
      <div className="grace-cal-weekdays" aria-hidden>{weekdays.map((w) => <div key={w} className="grace-cal-head">{w}</div>)}</div>
      <ol className="grace-cal" aria-label={title}>
        {Array.from({ length: lead }, (_, i) => <li key={`e${i}`} className="grace-cal-cell" data-empty aria-hidden />)}
        {Array.from({ length: last }, (_, i) => {
          const d = i + 1
          const key = iso(ym.y, ym.m, d)
          const items = byDay.get(key) ?? []
          return (
            <li key={key} className="grace-cal-cell" data-today={key === today || undefined}>
              <Text size="xs" fw={key === today ? 700 : 500} c="dimmed" component="time" dateTime={key}>{d}</Text>
              {items.slice(0, MAX).map((e) => (
                <UnstyledButton key={`${e.id}-${e.kind}`} className="grace-cal-item" data-overdue={e.overdue || undefined} onClick={() => open(e.id)}
                  title={`${e.name} — ${t(`suppliers.calKind.${e.kind}`)}`} aria-label={`${e.name} — ${t(`suppliers.calKind.${e.kind}`)}${e.overdue ? ` — ${t('suppliers.overdue')}` : ''}`}>
                  {e.kind === 'due' ? '⏱ ' : ''}{e.name}
                </UnstyledButton>
              ))}
              {items.length > MAX && <Text size="xs" c="dimmed">{t('tasks.moreItems', { count: items.length - MAX })}</Text>}
            </li>
          )
        })}
      </ol>
      {!q.isLoading && (q.data?.events.length ?? 0) === 0 && <Text size="sm" c="dimmed" mt="sm">{t('suppliers.calendarEmpty')}</Text>}
    </div>
  )
}
