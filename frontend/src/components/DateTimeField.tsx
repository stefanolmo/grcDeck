import { DateTimePicker } from '@mantine/dates'
import { useTranslation } from 'react-i18next'

const pad = (n: number) => String(n).padStart(2, '0')
/** ISO (UTC) → «AAAA-MM-GG HH:mm:ss» nel fuso del browser, come lo vuole il selettore. */
export const toLocalInput = (iso: string | null | undefined) => {
  if (!iso) return null
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return null
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:00`
}
/** «AAAA-MM-GG HH:mm:ss» locale → ISO con fuso (l'istante esatto). */
export const fromLocalInput = (v: string | null) => (v ? new Date(v.replace(' ', 'T')).toISOString() : null)

/** Data e ora (lingua dell'interfaccia). Il valore è un istante ISO 8601: l'API lo salva in UTC. */
export function DateTimeField({ label, description, required, disabled, value, onChange }: {
  label: string; description?: string; required?: boolean; disabled?: boolean
  value: string | null; onChange: (v: string | null) => void
}) {
  const { t, i18n } = useTranslation()
  const it = i18n.resolvedLanguage !== 'en'
  return (
    <DateTimePicker label={label} description={description} required={required} disabled={disabled}
      value={toLocalInput(value)} onChange={(v) => onChange(fromLocalInput(v))}
      valueFormat={it ? 'DD/MM/YYYY HH:mm' : 'YYYY-MM-DD HH:mm'} placeholder={it ? 'gg/mm/aaaa hh:mm' : 'yyyy-mm-dd hh:mm'}
      clearable={!required} clearButtonProps={{ 'aria-label': t('common.clear') }} submitButtonProps={{ 'aria-label': t('common.confirm') }}
      popoverProps={{ withinPortal: true }} />
  )
}
