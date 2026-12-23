import type { TFunction } from 'i18next'

/** Durate in minuti (come salvate) ⇄ giorni / ore / minuti (come inserite e mostrate). */
export function splitDuration(total: number | null | undefined): { d: number; h: number; m: number } {
  const n = Math.max(0, Math.round(total ?? 0))
  return { d: Math.floor(n / 1440), h: Math.floor((n % 1440) / 60), m: n % 60 }
}

export function joinDuration(d: number | null | undefined, h: number | null | undefined, m: number | null | undefined): number {
  return (Number(d) || 0) * 1440 + (Number(h) || 0) * 60 + (Number(m) || 0)
}

export function formatDuration(total: number | null | undefined, t: TFunction): string {
  if (total === null || total === undefined) return '—'
  const { d, h, m } = splitDuration(total)
  const parts = [d ? t('duration.d', { count: d }) : '', h ? t('duration.h', { count: h }) : '', m || (!d && !h) ? t('duration.m', { count: m }) : '']
  return parts.filter(Boolean).join(' ')
}
