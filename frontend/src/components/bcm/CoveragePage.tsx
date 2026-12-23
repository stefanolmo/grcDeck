import { Anchor, Loader, Stack, Switch, Table, Text, Title } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { EmptyState } from '../ui/EmptyState'
import { Notice } from '../ui/Notice'
import { StatusChip } from '../ui/StatusChip'
import { BiaChip } from './common'

interface Coverage {
  plans: { id: string; code: string; name: string; status: string }[]
  activities: { id: string; code: string; name: string; criticality: string | null; critical: boolean; covered: boolean; plans: { id: string; code: string; via: string; current: boolean }[] }[]
  uncovered_critical: number
}

/** Copertura (§12.9): attività e servizi × piani di continuità vigenti, con evidenza delle attività critiche scoperte. */
export function CoveragePage() {
  const { t } = useTranslation()
  const [onlyGaps, setOnlyGaps] = useState(false)
  const q = useQuery({ queryKey: ['bia-coverage'], queryFn: () => api<Coverage>('/bcm/coverage/') })
  if (!q.data) return <Loader />
  const rows = q.data.activities.filter((a) => !onlyGaps || (a.critical && !a.covered))
  return (
    <Stack>
      <Title order={3}>{t('continuity.coverageTitle')}</Title>
      <Text size="sm" c="dimmed" maw={820}>{t('continuity.coverageHelp')}</Text>
      {q.data.uncovered_critical > 0
        ? <Notice tone="critical" role="alert"><Text size="sm">{t('continuity.uncoveredCritical', { count: q.data.uncovered_critical })}</Text></Notice>
        : <Notice tone="info" role="status"><Text size="sm">{t('continuity.allCovered')}</Text></Notice>}
      <Switch label={t('continuity.onlyGaps')} checked={onlyGaps} onChange={(e) => setOnlyGaps(e.currentTarget.checked)} />
      {rows.length === 0 ? <EmptyState title={t('continuity.coverageEmptyTitle')} text={t('continuity.coverageEmptyText')} /> : (
        <Table.ScrollContainer minWidth={640}>
          <Table verticalSpacing="xs">
            <Table.Thead><Table.Tr><Table.Th>{t('bcm.activity')}</Table.Th><Table.Th>{t('bcm.ownCriticality')}</Table.Th><Table.Th>{t('continuity.coverage')}</Table.Th><Table.Th>{t('continuity.plans')}</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {rows.map((a) => (
                <Table.Tr key={a.id}>
                  <Table.Td><Anchor component={Link} to={`/inventory/activities?open=${a.id}`} size="sm">{a.code} {a.name}</Anchor></Table.Td>
                  <Table.Td><BiaChip code={a.criticality} /></Table.Td>
                  <Table.Td>{a.covered ? <StatusChip tone="ok" size="sm">{t('continuity.covered')}</StatusChip> : a.critical ? <StatusChip tone="critical" size="sm">{t('continuity.uncoveredBadge')}</StatusChip> : <StatusChip tone="neutral" size="sm">{t('continuity.notCovered')}</StatusChip>}</Table.Td>
                  <Table.Td>{a.plans.map((p) => (
                    <span key={p.id} style={{ marginRight: 8 }}>
                      <Anchor component={Link} to={`/bcm/plans?open=${p.id}`} size="sm">{p.code}</Anchor>
                      <Text span size="xs" c="dimmed"> {p.via === 'ancestor' ? t('continuity.viaParent') : ''}{p.current ? '' : ` ${t('continuity.notCurrent')}`}</Text>
                    </span>
                  ))}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
    </Stack>
  )
}
