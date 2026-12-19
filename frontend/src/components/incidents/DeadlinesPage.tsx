import { Anchor, Group, Stack, Table, Text, Title } from '@mantine/core'
import { IconClockCheck } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { useLabel } from '../../meta'
import { EmptyState } from '../ui/EmptyState'
import { CountdownChip, type NRow } from './common'

/** Passi di notifica ancora da inviare in tutti gli incidenti aperti, dal più urgente. */
export function DeadlinesPage() {
  const { t, i18n } = useTranslation()
  const label = useLabel()
  const q = useQuery({ queryKey: ['incident-deadlines'], refetchInterval: 60_000, queryFn: () => api<{ results: NRow[]; count: number }>('/incidents/deadlines/') })
  const rows = q.data?.results ?? []
  return (
    <Stack>
      <Stack gap={2}>
        <Title order={3}>{t('incidents.deadlinesTitle')}</Title>
        <Text size="sm" c="dimmed" maw={760}>{t('incidents.deadlinesHelp')}</Text>
      </Stack>
      {q.data && rows.length === 0 && <EmptyState icon={<IconClockCheck size={22} stroke={1.6} />} title={t('incidents.deadlinesEmptyTitle')} text={t('incidents.deadlinesEmptyText')} />}
      {rows.length > 0 && (
        <Table.ScrollContainer minWidth={640} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
          <Table highlightOnHover>
            <Table.Thead><Table.Tr><Table.Th>{t('entities.incident')}</Table.Th><Table.Th>{t('incidents.step')}</Table.Th><Table.Th>{t('incidents.dueAt')}</Table.Th><Table.Th>{t('incidents.countdown')}</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {rows.map((r) => (
                <Table.Tr key={r.id}>
                  <Table.Td><Anchor component={Link} to={`/incidents/incidents?open=${r.incident}`} underline="always" fw={600}>{r.incident_code} {r.incident_name}</Anchor></Table.Td>
                  <Table.Td>{label(r.label, r.step)}</Table.Td>
                  <Table.Td>{r.due_at ? new Date(r.due_at).toLocaleString(i18n.resolvedLanguage) : r.base === 'previous' ? t('incidents.afterPrevious') : t('incidents.onRequest')}</Table.Td>
                  <Table.Td><Group><CountdownChip row={r} /></Group></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
    </Stack>
  )
}
