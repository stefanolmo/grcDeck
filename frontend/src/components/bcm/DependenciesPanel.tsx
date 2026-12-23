import { Anchor, Loader, Stack, Table, Text } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { formatDuration } from '../../duration'
import { EmptyState } from '../ui/EmptyState'
import { Notice } from '../ui/Notice'
import { StatusChip } from '../ui/StatusChip'
import { BiaChip } from './common'

interface Dep {
  systems: { id: string; code: string; name: string }[]
  activities: { id: string; code: string; name: string; rto_reference: number | null; rto_outside: number | null; windows: unknown[]; in_critical_window: boolean; own_criticality: string | null; via: { id: string; code: string; name: string }[] }[]
}

/** Dipendenze a cascata (§12.8): attività e servizi impattati da un sistema, un fornitore o una sede, con RTO e fascia critica in corso. */
export function DependenciesPanel({ kind, id }: { kind: 'system' | 'supplier' | 'site'; id: string }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['bia-deps', kind, id], queryFn: () => api<Dep>(`/bcm/dependencies/${kind}/${id}/`) })
  if (!q.data) return <Loader />
  const d = q.data
  const now = d.activities.filter((a) => a.in_critical_window)
  return (
    <Stack>
      <Text size="sm" c="dimmed">{t(`bcm.deps.help_${kind}`)}</Text>
      {now.length > 0 && <Notice tone="critical" role="alert"><Text size="sm">{t('bcm.deps.nowCritical', { count: now.length })}</Text></Notice>}
      {d.activities.length === 0 ? <EmptyState title={t('bcm.deps.noneTitle')} text={t('bcm.deps.noneText')} /> : (
        <Table.ScrollContainer minWidth={560}>
          <Table verticalSpacing="xs">
            <Table.Thead><Table.Tr><Table.Th>{t('bcm.activity')}</Table.Th><Table.Th>{t('bcm.rtoReference')}</Table.Th><Table.Th>{t('bcm.deps.window')}</Table.Th>{kind !== 'system' && <Table.Th>{t('bcm.deps.via')}</Table.Th>}</Table.Tr></Table.Thead>
            <Table.Tbody>
              {d.activities.map((a) => (
                <Table.Tr key={a.id}>
                  <Table.Td><Anchor component={Link} to={`/inventory/activities?open=${a.id}`} size="sm">{a.code} {a.name}</Anchor> <BiaChip code={a.own_criticality} /></Table.Td>
                  <Table.Td>{formatDuration(a.rto_reference, t)}</Table.Td>
                  <Table.Td>{a.windows.length === 0 ? '—' : a.in_critical_window ? <StatusChip tone="critical" size="sm">{t('bcm.deps.inWindow')}</StatusChip> : <StatusChip tone="neutral" size="sm">{t('bcm.deps.outWindow')}</StatusChip>}</Table.Td>
                  {kind !== 'system' && <Table.Td>{a.via.map((v) => v.name).join(', ')}</Table.Td>}
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
    </Stack>
  )
}
