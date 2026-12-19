import { Anchor, Group, Stack, Table, Text } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { EmptyState } from '../ui/EmptyState'
import { fmtDate, LevelChip } from './common'

interface Summary {
  contracts: { id: string; code: string; name: string; supply_status: string; classification: string; risk_level: string; end_date: string | null }[]
  highest_classification: string | null; open_assessments: number; next_contract_end: string | null; next_review: string | null
}

/** Scheda del fornitore: riepilogo di tutte le sue forniture. */
export function SupplierSummary({ organizationId }: { organizationId: string }) {
  const { t, i18n } = useTranslation()
  const lang = i18n.resolvedLanguage
  const q = useQuery({ queryKey: ['supplier-summary', organizationId], queryFn: () => api<Summary>(`/suppliers/organizations/${organizationId}/summary/`) })
  const d = q.data
  if (!d) return null
  if (d.contracts.length === 0) return <EmptyState title={t('suppliers.noSupplies')} text={t('suppliers.noSuppliesText')} />
  return (
    <Stack gap="md">
      <Group gap="xl">
        <Stack gap={2}><Text size="xs" c="dimmed">{t('suppliers.highestClass')}</Text><LevelChip catalog="supply_classification" code={d.highest_classification} /></Stack>
        <Stack gap={2}><Text size="xs" c="dimmed">{t('suppliers.openAssessments')}</Text><Text fw={600}>{d.open_assessments}</Text></Stack>
        <Stack gap={2}><Text size="xs" c="dimmed">{t('suppliers.nextContractEnd')}</Text><Text fw={600}>{fmtDate(d.next_contract_end, lang)}</Text></Stack>
        <Stack gap={2}><Text size="xs" c="dimmed">{t('suppliers.nextReview')}</Text><Text fw={600}>{fmtDate(d.next_review, lang)}</Text></Stack>
      </Group>
      <Table.ScrollContainer minWidth={480} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
        <Table>
          <Table.Thead><Table.Tr><Table.Th>{t('entities.contract')}</Table.Th><Table.Th>{t('fields.contract.supply_classification')}</Table.Th><Table.Th>{t('fields.contract.supply_risk_level')}</Table.Th><Table.Th>{t('suppliers.contractEnd')}</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {d.contracts.map((c) => (
              <Table.Tr key={c.id}>
                <Table.Td><Anchor component={Link} to={`/suppliers/supply?open=${c.id}`} underline="always">{c.code} {c.name}</Anchor></Table.Td>
                <Table.Td><LevelChip catalog="supply_classification" code={c.classification} /></Table.Td>
                <Table.Td><LevelChip catalog="supply_risk_level" code={c.risk_level} /></Table.Td>
                <Table.Td>{fmtDate(c.end_date, lang)}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
    </Stack>
  )
}
