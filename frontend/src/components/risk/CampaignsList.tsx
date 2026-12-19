import { Button, Group, Stack, Text, Title } from '@mantine/core'
import { IconPlus } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import { useNavigate, useSearchParams } from 'react-router-dom'
import type { EntityMeta } from '../../api'
import { EntityPage } from '../entity/EntityPage'

/** Elenco delle campagne: il clic apre la pagina della campagna (percorso a 7 passi); «Nuova» usa la scheda a lato. */
export function CampaignsList({ meta }: { meta: EntityMeta }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [, setParams] = useSearchParams()
  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <Stack gap={2}>
          <Title order={3}>{t('entities.risk_campaign')}</Title>
          <Text size="sm" c="dimmed" maw={760}>{t('entityHelp.risk_campaign')}</Text>
        </Stack>
        {meta.permissions.includes('create') && (
          <Button leftSection={<IconPlus size={16} />} onClick={() => setParams({ open: 'new' })}>{t('entityNew.risk_campaign')}</Button>
        )}
      </Group>
      <EntityPage meta={meta} embedded onRowClick={(e) => navigate(`/risk/campaigns/${e.id}`)} />
    </Stack>
  )
}
