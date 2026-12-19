import { useTranslation } from 'react-i18next'
import { useCatalog, useCatalogOptions } from '../../catalogs'
import { useLabel } from '../../meta'
import { StatusChip, type Tone } from '../ui/StatusChip'

export const ASSESSMENT_TONE: Record<string, Tone> = {
  planned: 'neutral', sent: 'info', in_progress: 'info', completed: 'warn', in_review: 'warn', closed: 'ok', rejected: 'critical', cancelled: 'neutral',
}

export function AssessmentStatus({ status, overdue }: { status: string; overdue?: boolean }) {
  const { t } = useTranslation()
  return (
    <>
      <StatusChip tone={ASSESSMENT_TONE[status] ?? 'neutral'} size="sm">{t(`states.assessment_instance.${status}`, { defaultValue: status })}</StatusChip>
      {overdue && <StatusChip tone="critical" size="sm">{t('suppliers.overdue')}</StatusChip>}
    </>
  )
}

/** Classificazione o livello di rischio con il tono del catalogo (colore + testo). */
export function LevelChip({ catalog, code }: { catalog: 'supply_classification' | 'supply_risk_level'; code: string | null | undefined }) {
  const label = useLabel()
  const cat = useCatalog(catalog, false)
  if (!code) return <>—</>
  const item = cat.data?.items.find((i) => i.code === code)
  const tone = ((item?.data?.tone as Tone | undefined) ?? 'neutral')
  return <StatusChip tone={tone} size="sm">{item ? label(item.labels, code) : code}</StatusChip>
}

/** Etichetta di un codice di esito: se è un livello dei cataloghi di fornitura ne usa il nome. */
export function useOutcomeLabel() {
  const a = useCatalogOptions('supply_classification')
  return (code: string | null | undefined) => (code ? (a.find((o) => o.value === code)?.label ?? code) : '—')
}

export const fmtDate = (v: unknown, lang?: string) => (v ? new Date(`${String(v).slice(0, 10)}T00:00:00`).toLocaleDateString(lang) : '—')
