import { Anchor, Box, Group, Loader, Stack, Text } from '@mantine/core'
import { IconLink } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { api, type EntityMeta, type Relation, type RelationItem } from '../../api'
import { useLabel } from '../../meta'
import { EmptyState } from '../ui/EmptyState'
import { ToneDot } from '../ui/StatusChip'
import { MAX_NODES, RelationGraph, TONE_CYCLE } from './RelationGraph'

/** Relazioni di un elemento: mappa + elenco cliccabile. Il clic apre l'elemento collegato. */
export function RelationsPanel({ meta, id, name, incrementalId, onGoToDetails }: {
  meta: EntityMeta
  id: string
  name: string
  incrementalId: number
  onGoToDetails: () => void
}) {
  const { t } = useTranslation()
  const label = useLabel()
  const navigate = useNavigate()
  const rel = useQuery({ queryKey: ['relations', meta.key, id], queryFn: () => api<Relation[]>(`${meta.path}/${id}/relations/`) })
  const open = (item: RelationItem) => navigate(`${item.path}?open=${item.id}`)

  if (rel.isLoading) return <Loader />
  const relations = rel.data ?? []
  if (relations.length === 0) {
    return (
      <EmptyState icon={<IconLink size={22} stroke={1.6} />} title={t('relations.noneTitle')} text={t('relations.noneText')}
        actions={meta.permissions.includes('edit') ? [{ label: t('relations.goToDetails'), onClick: onGoToDetails }] : undefined} />
    )
  }
  const visibleTotal = relations.reduce((n, r) => n + r.items.length, 0)
  return (
    <Stack gap="md">
      <Box p="xs" style={{ border: '1px solid light-dark(var(--mantine-color-gray-3), var(--mantine-color-dark-4))', borderRadius: 'var(--mantine-radius-md)' }}>
        <RelationGraph centerName={name} centerId={incrementalId} relations={relations} onOpen={open} />
        {visibleTotal > MAX_NODES && <Text size="xs" c="dimmed" ta="center">{t('relations.moreInList', { count: visibleTotal - MAX_NODES })}</Text>}
      </Box>
      {relations.map((r, g) => (
        <Stack key={r.key} gap={4}>
          <Group gap={8}>
            <span data-tone={TONE_CYCLE[g % TONE_CYCLE.length]}><ToneDot tone={TONE_CYCLE[g % TONE_CYCLE.length]} /></span>
            <Text fw={600} size="sm">{label(r.labels, r.key)}</Text>
            <Text size="xs" c="dimmed">{r.count}</Text>
          </Group>
          {r.items.map((it) => (
            <Anchor key={it.id} component="button" type="button" ta="left" size="sm" ml={16} onClick={() => open(it)}>
              <Text span c="dimmed" size="xs" mr={6}>#{it.incremental_id}</Text>{it.name}
            </Anchor>
          ))}
          {r.hidden > 0 && <Text size="xs" c="dimmed" ml={16}>{t('relations.hidden', { count: r.hidden })}</Text>}
        </Stack>
      ))}
    </Stack>
  )
}
