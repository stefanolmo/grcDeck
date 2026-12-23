import { Anchor, Button, Group, Loader, Stack, Table, Text } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { EmptyState } from '../ui/EmptyState'
import { StatusChip } from '../ui/StatusChip'
import { PROCEDURE_TONE, type ProcedureInfo } from './AttuazionePanel'

interface Rows {
  counts: { missing: number; draft: number; current: number }
  total: number
  results: { id: string; name: string; framework: string; level: string | null; state: ProcedureInfo['state']; documents: ProcedureInfo['documents'] }[]
}

/** Requisiti che richiedono una procedura documentata: quali sono coperti da una procedura in vigore, quali in bozza, quali scoperti. */
export function ProceduresView({ fwId, onOpen }: { fwId: string | null; onOpen: (id: string) => void }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['procedures', fwId], queryFn: () => api<Rows>(`/compliance/procedures/${fwId ? `?framework=${fwId}` : ''}`) })
  if (!q.data) return <Loader />
  const d = q.data
  return (
    <Stack>
      <Text size="sm" c="dimmed" maw={820}>{t('compliance.proceduresHelp')}</Text>
      {d.total > 0 && (
        <Group gap="sm">
          <StatusChip tone="critical" size="sm">{t('compliance.procedureCount.missing', { count: d.counts.missing })}</StatusChip>
          <StatusChip tone="warn" size="sm">{t('compliance.procedureCount.draft', { count: d.counts.draft })}</StatusChip>
          <StatusChip tone="ok" size="sm">{t('compliance.procedureCount.current', { count: d.counts.current })}</StatusChip>
        </Group>
      )}
      {d.total === 0 ? <EmptyState title={t('compliance.noProceduresTitle')} text={t('compliance.noProceduresText')} /> : (
        <Table.ScrollContainer minWidth={640}>
          <Table verticalSpacing="xs">
            <Table.Thead><Table.Tr><Table.Th>{t('entities.requirement')}</Table.Th><Table.Th>{t('fields.requirement.mitigation_level')}</Table.Th><Table.Th>{t('compliance.procedureTitle')}</Table.Th><Table.Th>{t('compliance.procedureDocs')}</Table.Th><Table.Th /></Table.Tr></Table.Thead>
            <Table.Tbody>
              {d.results.map((r) => (
                <Table.Tr key={r.id}>
                  <Table.Td>{r.framework} {r.name}</Table.Td>
                  <Table.Td>{r.level ?? '—'}</Table.Td>
                  <Table.Td><StatusChip tone={PROCEDURE_TONE[r.state ?? 'missing']} size="sm">{t(`compliance.procedureState.${r.state}`)}</StatusChip></Table.Td>
                  <Table.Td>{r.documents.filter((x) => x.procedure).map((x) => (
                    <Anchor key={x.id} component={Link} to={`/policies/documents?open=${x.id}`} size="sm" mr="xs">{x.code}</Anchor>
                  ))}</Table.Td>
                  <Table.Td><Button size="xs" variant="default" aria-label={t('compliance.openRequirement', { name: r.name })} onClick={() => onOpen(r.id)}>{t('compliance.openBtn')}</Button></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
    </Stack>
  )
}
