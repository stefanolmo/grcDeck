import { Alert, Anchor, Button, Group, Modal, Select, Stack, Table, Text, Title } from '@mantine/core'
import { IconClipboardCheck } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { useCatalogOptions } from '../../catalogs'
import { errorMessage } from '../../errors'
import { useMeta } from '../../meta'
import { EmptyState } from '../ui/EmptyState'
import { AssessmentStatus, fmtDate, useOutcomeLabel } from './common'

interface Overview {
  timeline: { id: string; code: string; name: string; assessment_type: string; status: string; planned_date: string | null; due_date: string | null; outcome: string; overdue: boolean; score: number | null; max_score: number | null; recipient_kind: string }[]
  systems: { id: string; name: string }[]
  risks: { id: string; code: string; name: string }[]
  actions: { id: string; code: string; name: string; status: string; due_date: string | null }[]
}

/** Scheda fornitura: timeline degli assessment con esiti, sistemi coinvolti, rischi pertinenti del catalogo, azioni generate. */
export function ContractPanel({ contractId }: { contractId: string }) {
  const { t, i18n } = useTranslation()
  const qc = useQueryClient()
  const lang = i18n.resolvedLanguage
  const types = useCatalogOptions('assessment_types')
  const outcomeLabel = useOutcomeLabel()
  const imeta = useMeta().data?.find((m) => m.key === 'assessment_instance')
  const q = useQuery({ queryKey: ['contract-overview', contractId], queryFn: () => api<Overview>(`/suppliers/contracts/${contractId}/overview/`) })
  const [creating, setCreating] = useState(false)
  const [type, setType] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const create = useMutation({
    mutationFn: () => api('/suppliers/assessments/', { method: 'POST', body: { fields: { contract: contractId, assessment_type: type } } }),
    onSuccess: () => { setCreating(false); setType(null); setError(null); void qc.invalidateQueries({ queryKey: ['contract-overview', contractId] }) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const data = q.data
  return (
    <Stack gap="lg">
      <Group justify="space-between">
        <Title order={5}>{t('suppliers.timeline')}</Title>
        {imeta?.permissions.includes('create') && <Button size="xs" variant="light" onClick={() => setCreating(true)}>{t('suppliers.newAssessment')}</Button>}
      </Group>
      {data && data.timeline.length === 0 && <EmptyState icon={<IconClipboardCheck size={22} stroke={1.6} />} title={t('suppliers.timelineEmptyTitle')} text={t('suppliers.timelineEmptyText')} />}
      {data && data.timeline.length > 0 && (
        <Table.ScrollContainer minWidth={560} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
          <Table>
            <Table.Thead><Table.Tr><Table.Th>{t('suppliers.assessment')}</Table.Th><Table.Th>{t('suppliers.statusCol')}</Table.Th><Table.Th>{t('suppliers.dueCol')}</Table.Th><Table.Th>{t('suppliers.outcome')}</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {data.timeline.map((i) => (
                <Table.Tr key={i.id}>
                  <Table.Td><Anchor component={Link} to={`/suppliers/assessments?open=${i.id}`} underline="always">{types.find((x) => x.value === i.assessment_type)?.label ?? i.assessment_type}</Anchor></Table.Td>
                  <Table.Td><AssessmentStatus status={i.status} overdue={i.overdue} /></Table.Td>
                  <Table.Td>{fmtDate(i.due_date ?? i.planned_date, lang)}</Table.Td>
                  <Table.Td>{i.outcome ? outcomeLabel(i.outcome) : '—'}{i.score !== null && i.max_score ? ` (${i.score}/${i.max_score})` : ''}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      <Stack gap={4}>
        <Title order={5}>{t('suppliers.systems')}</Title>
        {data?.systems.length ? data.systems.map((s) => <Text key={s.id} size="sm">{s.name}</Text>) : <Text size="sm" c="dimmed">{t('suppliers.noSystems')}</Text>}
      </Stack>
      {!!data?.risks.length && (
        <Stack gap={4}>
          <Title order={5}>{t('suppliers.risks')}</Title>
          <Text size="xs" c="dimmed">{t('suppliers.risksHelp')}</Text>
          {data.risks.map((r) => <Text key={r.id} size="sm">{r.code} · {r.name}</Text>)}
        </Stack>
      )}
      <Stack gap={4}>
        <Title order={5}>{t('suppliers.actions')}</Title>
        {data?.actions.length ? data.actions.map((a) => (
          <Anchor key={a.id} component={Link} to={`/tasks/actions?open=${a.id}`} size="sm" underline="always">{a.code} {a.name} — {t(`states.action.${a.status}`, { defaultValue: a.status })}</Anchor>
        )) : <Text size="sm" c="dimmed">{t('suppliers.noActions')}</Text>}
      </Stack>
      <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened={creating} onClose={() => setCreating(false)} title={t('suppliers.newAssessment')} centered>
        <Stack gap="sm">
          <Text size="sm" c="dimmed">{t('suppliers.newAssessmentHelp')}</Text>
          <Select label={t('fields.assessment_instance.assessment_type')} data={types} value={type} onChange={setType} required />
          {error && <Alert color="red" role="alert">{error}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setCreating(false)}>{t('common.cancel')}</Button>
            <Button loading={create.isPending} disabled={!type} onClick={() => create.mutate()}>{t('common.create')}</Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
