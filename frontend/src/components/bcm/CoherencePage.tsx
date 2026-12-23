import { Loader, Stack, Text, Title } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { Notice } from '../ui/Notice'
import { CoherenceList, type CoherenceItem } from './BiaCampaignPage'

/** Report «Coerenza BIA» generale (§12.7): avvisi sullo stato attuale, mai blocchi, più le anomalie della gerarchia. */
export function CoherencePage() {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['bia-coherence', 'all'], queryFn: () => api<{ results: CoherenceItem[]; hierarchy: { id: string; code: string; name: string; issue: string; level?: number; count?: number }[] }>('/bcm/coherence/') })
  if (!q.data) return <Loader />
  return (
    <Stack>
      <Title order={3}>{t('bcm.coh.title')}</Title>
      <Text size="sm" c="dimmed" maw={820}>{t('bcm.coh.help')}</Text>
      <CoherenceList items={q.data.results} />
      {q.data.hierarchy.length > 0 && (
        <Stack gap="xs">
          <Title order={5}>{t('bcm.coh.hierarchyTitle')}</Title>
          {q.data.hierarchy.map((h, i) => (
            <Notice key={`${h.id}-${h.issue}-${i}`} tone="warn" role="status"><Text size="sm">{t(`bcm.coh.h_${h.issue}`)}: {h.code} {h.name}</Text></Notice>
          ))}
        </Stack>
      )}
    </Stack>
  )
}
