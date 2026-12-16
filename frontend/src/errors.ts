import type { TFunction } from 'i18next'
import { ApiError } from './api'

export function errorMessage(t: TFunction, err: unknown): string {
  if (!(err instanceof ApiError)) return t('errors.unknown_error')
  const data = (err.data ?? {}) as { reason?: string; max_mb?: number }
  if (err.code === 'invalid_custom_field') {
    return t('errors.invalid_custom_field', {
      reason: t(`errors.field_reason.${data.reason}`, { defaultValue: data.reason ?? '' }),
    })
  }
  return t(`errors.${err.code}`, { defaultValue: t('errors.unknown_error'), max_mb: data.max_mb })
}
