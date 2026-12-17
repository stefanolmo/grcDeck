import { DateInput } from '@mantine/dates'
import { useTranslation } from 'react-i18next'

/** Campo data con formato e calendario nella lingua dell'interfaccia (il controllo nativo del browser segue il SO).
 *  Il valore resta ISO `YYYY-MM-DD`, come lo vuole l'API. */
export function DateField({ label, description, required, disabled, value, onChange }: {
  label: string
  description?: string
  required?: boolean
  disabled?: boolean
  value: string | null
  onChange: (v: string | null) => void
}) {
  const { t, i18n } = useTranslation()
  const it = i18n.resolvedLanguage !== 'en'
  return (
    <DateInput label={label} description={description} required={required} disabled={disabled}
      value={value ? value.slice(0, 10) : null} onChange={(v) => onChange(v ? v.slice(0, 10) : null)}
      valueFormat={it ? 'DD/MM/YYYY' : 'YYYY-MM-DD'} placeholder={it ? 'gg/mm/aaaa' : 'yyyy-mm-dd'}
      clearable={!required} clearButtonProps={{ 'aria-label': t('common.clear') }} popoverProps={{ withinPortal: true }} />
  )
}
