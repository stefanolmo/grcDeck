import { ActionIcon, Group, Loader, Text, UnstyledButton } from '@mantine/core'
import { IconChevronLeft, IconChevronRight } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Entity, EntityMeta } from '../../api'
import { isOverdue, todayIso, useActions } from './common'

const pad = (n: number) => String(n).padStart(2, '0')
const iso = (y: number, m: number, d: number) => `${y}-${pad(m + 1)}-${pad(d)}`
const MAX_PER_DAY = 3

/** Calendario mensile delle scadenze (lunedì primo giorno). */
export function ActionCalendar({ meta, query, onOpen }: { meta: EntityMeta; query: string; onOpen: (id: string) => void }) {
  const { t, i18n } = useTranslation()
  const now = new Date()
  const [ym, setYm] = useState({ y: now.getFullYear(), m: now.getMonth() })
  const last = new Date(ym.y, ym.m + 1, 0).getDate()
  const q = `${query}&f.due_date__gte=${iso(ym.y, ym.m, 1)}&f.due_date__lte=${iso(ym.y, ym.m, last)}`
  const list = useActions(meta.path, q)
  const lang = i18n.resolvedLanguage
  const lead = (new Date(ym.y, ym.m, 1).getDay() + 6) % 7 // quanti giorni del mese precedente prima del giorno 1
  const byDay = new Map<string, Entity[]>()
  for (const a of list.data?.results ?? []) {
    const k = String(a.fields.due_date)
    byDay.set(k, [...(byDay.get(k) ?? []), a])
  }
  const shift = (d: number) => setYm((c) => { const n = new Date(c.y, c.m + d, 1); return { y: n.getFullYear(), m: n.getMonth() } })
  const title = new Date(ym.y, ym.m, 1).toLocaleDateString(lang, { month: 'long', year: 'numeric' })
  const weekdays = Array.from({ length: 7 }, (_, i) => new Date(2024, 0, 1 + i).toLocaleDateString(lang, { weekday: 'short' }))
  const today = todayIso()
  return (
    <div>
      <Group justify="space-between" mb="sm">
        <Group gap={4}>
          <ActionIcon variant="default" aria-label={t('tasks.prevMonth')} onClick={() => shift(-1)}><IconChevronLeft size={16} /></ActionIcon>
          <ActionIcon variant="default" aria-label={t('tasks.nextMonth')} onClick={() => shift(1)}><IconChevronRight size={16} /></ActionIcon>
          <Text fw={600} tt="capitalize" ml="xs" aria-live="polite">{title}</Text>
        </Group>
        {list.isFetching && <Loader size="xs" />}
      </Group>
      <div className="grace-cal-weekdays" aria-hidden>
        {weekdays.map((w) => <div key={w} className="grace-cal-head">{w}</div>)}
      </div>
      <ol className="grace-cal" aria-label={title}>
        {Array.from({ length: lead }, (_, i) => <li key={`e${i}`} className="grace-cal-cell" data-empty aria-hidden />)}
        {Array.from({ length: last }, (_, i) => {
          const d = i + 1
          const key = iso(ym.y, ym.m, d)
          const items = byDay.get(key) ?? []
          return (
            <li key={key} className="grace-cal-cell" data-today={key === today || undefined}>
              <Text size="xs" fw={key === today ? 700 : 500} c="dimmed" component="time" dateTime={key}>{d}</Text>
              {items.slice(0, MAX_PER_DAY).map((a) => (
                <UnstyledButton key={a.id} className="grace-cal-item" data-overdue={isOverdue(a) || undefined} onClick={() => onOpen(a.id)}
                  title={`${a.code} ${a.name}`} aria-label={`${a.code} ${a.name}${isOverdue(a) ? ` — ${t('tasks.overdue')}` : ''}`}>
                  {a.code} {a.name}
                </UnstyledButton>
              ))}
              {items.length > MAX_PER_DAY && <Text size="xs" c="dimmed">{t('tasks.moreItems', { count: items.length - MAX_PER_DAY })}</Text>}
            </li>
          )
        })}
      </ol>
      {!list.isLoading && (list.data?.count ?? 0) === 0 && <Text size="sm" c="dimmed" mt="sm">{t('tasks.calendarEmpty')}</Text>}
    </div>
  )
}
