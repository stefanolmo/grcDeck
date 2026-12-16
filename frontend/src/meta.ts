import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api, type EntityMeta, type Labels } from './api'

export function useMeta() {
  return useQuery({
    queryKey: ['meta'],
    queryFn: async () => (await api<{ entities: EntityMeta[] }>('/meta')).entities,
    staleTime: 30_000,
  })
}

/** Etichetta nella lingua corrente con ripiego sull'altra lingua. */
export function useLabel() {
  const { i18n } = useTranslation()
  const lang = (i18n.resolvedLanguage === 'en' ? 'en' : 'it') as 'it' | 'en'
  return (labels: Labels | undefined, fallback = '') =>
    labels?.[lang] || labels?.it || labels?.en || fallback
}
