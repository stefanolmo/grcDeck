import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api, type Entity, type EntityMeta } from '../../api'
import { useCatalog } from '../../catalogs'
import { useLabel, useMeta } from '../../meta'
import { StatusChip, type Tone } from '../ui/StatusChip'

export const CAMPAIGN_RUNNING = ['in_progress', 'plan_submitted']

export function useEntityMeta(key: string): EntityMeta | undefined {
  return useMeta().data?.find((m) => m.key === key)
}

export interface Phases {
  status: string
  systems: { total: number; included: number; to_review?: number }
  groups: { total: number }
  assessments: { total: number; applicable: number; excluded: number; evaluated: number; above_threshold: number }
  plan: { id: string; revision: number; status: string } | null
}

export function usePhases(campaignId: string) {
  return useQuery({ queryKey: ['phases', campaignId], queryFn: () => api<Phases>(`/risk/campaigns/${campaignId}/phases/`) })
}

export function useCampaign(id: string) {
  return useQuery({ queryKey: ['entity', 'risk_campaign', id], queryFn: async () => api<Entity>(`/risk/campaigns/${id}/`) })
}

/** Chip della fascia di rischio (colore dal tono del catalogo, testo sempre presente). */
export function BandChip({ band, score }: { band: string | null | undefined; score?: number | null }) {
  const bands = useCatalog('risk_bands', false)
  const label = useLabel()
  const { t } = useTranslation()
  if (!band) return <>—</>
  const item = bands.data?.items.find((i) => i.code === band)
  const tone = ((item?.data.tone as string | undefined) ?? 'neutral') as Tone
  return <StatusChip tone={tone} size="sm">{label(item?.labels, band)}{score != null ? ` · ${score}` : ''}<span className="grace-sr">{` ${t('risk.score')}`}</span></StatusChip>
}
