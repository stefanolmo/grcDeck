import { Anchor, Button, Group, Loader, Select, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconPlus, IconTruck } from '@tabler/icons-react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { api } from '../../api'
import { useCatalogOptions } from '../../catalogs'
import { useMeta } from '../../meta'
import { EntityDrawer } from '../entity/EntityDrawer'
import { ImportExportMenu } from '../ImportExport'
import { EmptyState } from '../ui/EmptyState'
import { StatusChip } from '../ui/StatusChip'
import { fmtDate, LevelChip } from './common'

interface Row {
  id: string; code: string; name: string; subject: string; suppliers: string[]; supply_status: string; classification: string; risk_level: string
  referent: string; end_date: string | null; next_review_date: string | null; open_assessments: number; overdue_assessments: number
  next_due: string | null; missing_referent: boolean
}

/** Forniture (contratti) con classificazione, rischio, stato degli assessment e prossime scadenze. */
export function SupplyPage() {
  const { t, i18n } = useTranslation()
  const meta = useMeta().data?.find((m) => m.key === 'contract')
  const classes = useCatalogOptions('supply_classification')
  const [q, setQ] = useState('')
  const [dq] = useDebouncedValue(q, 300)
  const [status, setStatus] = useState<string | null>(null)
  const [cls, setCls] = useState<string | null>(null)
  const [params, setParams] = useSearchParams()
  const open = params.get('open')
  const setOpen = (v: string | null) => setParams((p) => { const n = new URLSearchParams(p); if (v) n.set('open', v); else n.delete('open'); return n }, { replace: !v })
  const qs = new URLSearchParams({ q: dq, ...(status ? { supply_status: status } : {}), ...(cls ? { supply_classification: cls } : {}) }).toString()
  const list = useQuery({ queryKey: ['supply', qs], placeholderData: keepPreviousData, queryFn: () => api<{ results: Row[]; count: number }>(`/suppliers/supply/?${qs}`) })
  const rows = list.data?.results ?? []
  const lang = i18n.resolvedLanguage
  const statuses = ['in_valutazione', 'attiva', 'in_rinnovo', 'cessata'].map((s) => ({ value: s, label: t(`fieldOptions.contract.supply_status.${s}`) }))
  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <Stack gap={2}>
          <Title order={3}>{t('suppliers.supplyTitle')}</Title>
          <Text size="sm" c="dimmed" maw={760}>{t('suppliers.supplyHelp')}</Text>
        </Stack>
        <Group gap="sm">
          {meta && <ImportExportMenu profile="entity:contract" canImport={meta.permissions.includes('import')} canExport={meta.permissions.includes('export')} onImported={() => void list.refetch()} />}
          {meta?.permissions.includes('create') && <Button leftSection={<IconPlus size={16} />} onClick={() => setOpen('new')}>{t('suppliers.newSupply')}</Button>}
        </Group>
      </Group>
      <Group align="flex-end">
        <TextInput label={t('suppliers.search')} placeholder={t('suppliers.searchPlaceholder')} value={q} onChange={(e) => setQ(e.currentTarget.value)} w={260} />
        <Select label={t('fields.contract.supply_status')} clearable data={statuses} value={status} onChange={setStatus} w={190} />
        <Select label={t('fields.contract.supply_classification')} clearable data={classes} value={cls} onChange={setCls} w={190} />
        {list.isFetching && <Loader size="xs" mb={10} />}
      </Group>
      {list.data && rows.length === 0 && <EmptyState icon={<IconTruck size={22} stroke={1.6} />} title={t('suppliers.supplyEmptyTitle')} text={t('suppliers.supplyEmptyText')} />}
      {rows.length > 0 && (
        <Table.ScrollContainer minWidth={980} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
          <Table highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('entities.contract')}</Table.Th><Table.Th>{t('suppliers.supplier')}</Table.Th><Table.Th>{t('fields.contract.supply_status')}</Table.Th>
                <Table.Th>{t('fields.contract.supply_classification')}</Table.Th><Table.Th>{t('fields.contract.supply_risk_level')}</Table.Th>
                <Table.Th>{t('suppliers.assessments')}</Table.Th><Table.Th>{t('suppliers.nextDue')}</Table.Th><Table.Th>{t('suppliers.contractEnd')}</Table.Th><Table.Th>{t('fields.contract.next_review_date')}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {rows.map((r) => (
                <Table.Tr key={r.id}>
                  <Table.Td>
                    <Anchor component="button" type="button" underline="always" fw={600} ta="left" onClick={() => setOpen(r.id)}>{r.code} {r.name}</Anchor>
                    {r.missing_referent && <Text size="xs" c="red">{t('suppliers.missingReferent')}</Text>}
                  </Table.Td>
                  <Table.Td>{r.suppliers.join(', ') || '—'}</Table.Td>
                  <Table.Td><StatusChip tone={r.supply_status === 'attiva' ? 'ok' : r.supply_status === 'cessata' ? 'neutral' : 'info'} size="sm">{t(`fieldOptions.contract.supply_status.${r.supply_status}`, { defaultValue: r.supply_status })}</StatusChip></Table.Td>
                  <Table.Td><LevelChip catalog="supply_classification" code={r.classification} /></Table.Td>
                  <Table.Td><LevelChip catalog="supply_risk_level" code={r.risk_level} /></Table.Td>
                  <Table.Td>
                    {r.open_assessments}{r.overdue_assessments > 0 && <StatusChip tone="critical" size="sm">{t('suppliers.overdueN', { count: r.overdue_assessments })}</StatusChip>}
                  </Table.Td>
                  <Table.Td>{fmtDate(r.next_due, lang)}</Table.Td>
                  <Table.Td>{fmtDate(r.end_date, lang)}</Table.Td>
                  <Table.Td>{fmtDate(r.next_review_date, lang)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      {meta && open && <EntityDrawer meta={meta} id={open} onClose={() => { setOpen(null); void list.refetch() }} />}
    </Stack>
  )
}
