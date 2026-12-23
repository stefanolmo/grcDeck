import type { TFunction } from 'i18next'
import { ApiError } from './api'

export function errorMessage(t: TFunction, err: unknown): string {
  if (!(err instanceof ApiError)) return t('errors.unknown_error')
  const data = (err.data ?? {}) as { reason?: string; max_mb?: number; detail?: string }
  if (err.code === 'invalid_custom_field') {
    return t('errors.invalid_custom_field', {
      reason: t(`errors.field_reason.${data.reason}`, { defaultValue: data.reason ?? '' }),
    })
  }
  if (err.code === 'invalid_field') {
    const f = (err.data ?? {}) as { field?: string; reason?: string }
    return t('errors.invalid_field', { field: f.field ?? '', reason: t(`errors.field_reason.${f.reason}`, { defaultValue: f.reason ?? '' }) })
  }
  if (err.code === 'catalog_field_required' || err.code === 'catalog_field_invalid') {
    return t(`errors.${err.code}`, { field: ((err.data ?? {}) as { field?: string }).field ?? '' })
  }
  if (err.code === 'bia_record_invalid') {
    const list = ((err.data ?? {}) as { errors?: { code: string; band?: string; window?: number; min?: number }[] }).errors ?? []
    return `${t('errors.bia_record_invalid')} ${list.map((e) => t(`bcm.recordError.${e.code}`, { defaultValue: e.code, min: e.min ?? '', band: e.band ?? '' })).join('; ')}`
  }
  if (err.code === 'continuity_test_invalid') {
    const list = ((err.data ?? {}) as { errors?: string[] }).errors ?? []
    return `${t('errors.continuity_test_invalid')} ${list.map((e) => t(`continuity.missing.${e}`, { defaultValue: e })).join('; ')}`
  }
  if (err.code === 'bia_window_invalid') {
    const d = (err.data ?? {}) as { index?: number; errors?: string[] }
    return `${t('errors.bia_window_invalid', { n: (d.index ?? 0) + 1 })} ${(d.errors ?? []).map((e) => t(`bcm.windowError.${e}`, { defaultValue: e })).join(', ')}`
  }
  if (err.code === 'workflow_field_required') return t('errors.workflow_field_required', { field: ((err.data ?? {}) as { field?: string }).field ?? '' })
  if (err.code === 'entra_verify_failed' && data.detail) return `${t('errors.entra_verify_failed')} ${data.detail}`
  return t(`errors.${err.code}`, { defaultValue: t('errors.unknown_error'), ...(err.data as object | null), max_mb: data.max_mb, count: (data as { count?: number }).count })
}
