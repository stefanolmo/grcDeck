import type { ReactNode } from 'react'
import { useCatalog } from '../../catalogs'
import { useLabel } from '../../meta'
import { StatusChip, type Tone } from '../ui/StatusChip'

const SCALE_TONES: Tone[] = ['ok', 'info', 'warn', 'high', 'critical']

/** Etichetta di un codice di catalogo nella lingua corrente (e, per la scala BIA, il tono in base alla posizione). */
export function useCatalogLabel(catalog: string) {
  const cat = useCatalog(catalog, false)
  const label = useLabel()
  return (code: string | null | undefined) => {
    if (!code) return '—'
    const it = cat.data?.items.find((i) => i.code === code)
    return it ? label(it.labels, code) : code
  }
}

/** Livello della scala BIA come chip (colore + testo). */
export function BiaChip({ code, size = 'sm' }: { code: string | null | undefined; size?: 'sm' | 'md' }) {
  const scale = useCatalog('bia_scale', false)
  const label = useCatalogLabel('bia_scale')
  if (!code) return <>—</>
  const i = scale.data?.items.findIndex((x) => x.code === code) ?? -1
  const n = scale.data?.items.length ?? 0
  const tone = i < 0 || n < 2 ? 'neutral' : SCALE_TONES[Math.min(SCALE_TONES.length - 1, Math.round((i * (SCALE_TONES.length - 1)) / (n - 1)))]
  return <StatusChip tone={tone} size={size}>{label(code)}</StatusChip>
}

export function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(140px, 34%) 1fr', gap: 12, padding: '4px 0' }}>
      <span style={{ fontSize: 'var(--mantine-font-size-sm)', fontWeight: 600 }}>{label}</span>
      <span style={{ fontSize: 'var(--mantine-font-size-sm)' }}>{children}</span>
    </div>
  )
}
