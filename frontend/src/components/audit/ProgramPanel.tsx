import { Anchor, Stack, Table, Text } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type Entity, type Page } from '../../api'
import { EmptyState } from '../ui/EmptyState'
import { StatusChip } from '../ui/StatusChip'

/** Audit del programma annuale con il loro avanzamento. */
export function ProgramPanel({ programId }: { programId: string }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['program-audits', programId], queryFn: () => api<Page<Entity>>(`/audit/audits/?f.program=${programId}&page_size=100&ordering=incremental_id`) })
  if (!q.data) return null
  if (q.data.results.length === 0) return <EmptyState title={t('audit.programEmptyTitle')} text={t('audit.programEmptyText')} />
  return (
    <Stack gap="xs">
      <Text size="sm" c="dimmed">{t('audit.programHelp')}</Text>
      <Table>
        <Table.Thead><Table.Tr><Table.Th>{t('entities.audit')}</Table.Th><Table.Th>{t('fields.audit.audit_type')}</Table.Th><Table.Th>{t('fields.audit.planned_start')}</Table.Th><Table.Th>{t('fields.audit.status')}</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>
          {q.data.results.map((a) => (
            <Table.Tr key={a.id}>
              <Table.Td><Anchor component={Link} to={`/audit/audits?open=${a.id}`} underline="always">{String(a.fields.code)} {a.name}</Anchor></Table.Td>
              <Table.Td>{t(`fieldOptions.audit.audit_type.${String(a.fields.audit_type)}`)}</Table.Td>
              <Table.Td>{a.fields.planned_start ? String(a.fields.planned_start) : '—'}</Table.Td>
              <Table.Td><StatusChip tone={a.fields.status === 'closed' ? 'ok' : a.fields.status === 'planned' ? 'neutral' : 'info'} size="sm">{t(`states.audit.${String(a.fields.status)}`)}</StatusChip></Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Stack>
  )
}
