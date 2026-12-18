import { useQuery } from '@tanstack/react-query'
import { api, type Labels } from './api'
import { useLabel } from './meta'

export interface CatalogItem {
  id: string
  code: string
  labels: Labels
  description: string
  order: number
  is_active: boolean
  data: Record<string, unknown>
  version: number
}
export interface CatalogField { name: string; type: 'int' | 'number' | 'text' | 'bool' | 'enum' | 'catalog'; required: boolean; choices: string[]; ref: string | null }
export interface CatalogData { key: string; single: boolean; fields: CatalogField[]; items: CatalogItem[] }

export function useCatalog(key: string | null | undefined, activeOnly = true) {
  return useQuery({
    queryKey: ['catalog', key, activeOnly],
    enabled: !!key,
    staleTime: 60_000,
    queryFn: () => api<CatalogData>(`/catalogs/${key}/${activeOnly ? '?active=1' : ''}`),
  })
}

/** Opzioni {value, label} di un catalogo nella lingua corrente. */
export function useCatalogOptions(key: string | null | undefined) {
  const label = useLabel()
  const q = useCatalog(key)
  return (q.data?.items ?? []).map((i) => ({ value: i.code, label: label(i.labels, i.code) }))
}
