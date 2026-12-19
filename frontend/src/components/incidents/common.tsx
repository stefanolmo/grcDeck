import { useEffect, useState } from 'react'
import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'
import { StatusChip, type Tone } from '../ui/StatusChip'

export interface NRow {
  id: string; incident: string; regime: string; step: string; label: { it?: string; en?: string }; base: string | null; previous_step: string | null
  due_at: string | null; window_start: string | null; status: 'to_send' | 'sent' | 'not_due'; sent_at: string | null
  protocol_reference: string; not_due_reason: string; attachment: string[]; remaining_seconds: number | null; overdue: boolean
  incident_name?: string; incident_code?: string
}

/** Ora corrente che si aggiorna da sola (countdown vivi senza ricaricare la pagina). */
export function useNow(ms = 30_000) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => { const id = window.setInterval(() => setNow(Date.now()), ms); return () => window.clearInterval(id) }, [ms])
  return now
}

export function fmtDuration(totalSeconds: number, t: TFunction): string {
  const s = Math.abs(Math.round(totalSeconds))
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60)
  if (d > 0) return t('incidents.dur.dh', { d, h })
  if (h > 0) return t('incidents.dur.hm', { h, m })
  return t('incidents.dur.m', { m: Math.max(m, 1) })
}

/** Tono del countdown: critico se scaduta o a meno di 1 h, ambra sotto metà tempo, altrimenti informativo. */
export function countdownTone(r: Pick<NRow, 'due_at' | 'window_start' | 'status'>, now: number): { tone: Tone; seconds: number | null } {
  if (r.status !== 'to_send') return { tone: r.status === 'sent' ? 'ok' : 'neutral', seconds: null }
  if (!r.due_at) return { tone: 'neutral', seconds: null }
  const due = new Date(r.due_at).getTime()
  const seconds = (due - now) / 1000
  const start = r.window_start ? new Date(r.window_start).getTime() : due - 24 * 3600 * 1000
  const total = Math.max((due - start) / 1000, 1)
  if (seconds <= 0 || seconds <= 3600) return { tone: 'critical', seconds }
  return { tone: seconds <= total / 2 ? 'warn' : 'info', seconds }
}

/** Countdown con colore E testo (il colore da solo non basta). */
export function CountdownChip({ row }: { row: Pick<NRow, 'due_at' | 'window_start' | 'status' | 'sent_at'> }) {
  const { t, i18n } = useTranslation()
  const now = useNow()
  const { tone, seconds } = countdownTone(row, now)
  if (row.status === 'sent') return <StatusChip tone="ok" size="sm">{t('incidents.sentOn', { date: row.sent_at ? new Date(row.sent_at).toLocaleString(i18n.resolvedLanguage) : '' })}</StatusChip>
  if (row.status === 'not_due') return <StatusChip tone="neutral" size="sm">{t('incidents.notDue')}</StatusChip>
  if (seconds === null) return <StatusChip tone="neutral" size="sm">{row.due_at === null ? t('incidents.noDeadline') : ''}</StatusChip>
  return <StatusChip tone={tone} size="sm">{seconds <= 0 ? t('incidents.overdueBy', { time: fmtDuration(seconds, t) }) : t('incidents.remaining', { time: fmtDuration(seconds, t) })}</StatusChip>
}
