import { ActionIcon, Anchor, Button, Group, Modal, Paper, Select, Stack, Table, Text, TextInput, Textarea, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconPlus, IconTrash } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type Entity, type EntityMeta, type Page } from '../../api'
import { useCatalog } from '../../catalogs'
import { formatDuration } from '../../duration'
import { errorMessage } from '../../errors'
import { useLabel } from '../../meta'
import { DateField } from '../DateField'
import { DurationField } from '../DurationField'
import { EmptyState } from '../ui/EmptyState'
import { Notice } from '../ui/Notice'
import { StatusChip, type Tone } from '../ui/StatusChip'
import { BiaChip, Row, useCatalogLabel } from './common'

const OUTCOME_TONE: Record<string, Tone> = { passed: 'ok', partial: 'warn', failed: 'critical' }

// --- piano di continuità -------------------------------------------------------------------------------------------------------
interface PlanOverview {
  status: string
  document: { id: string; name: string; code: string; status: string; current: boolean } | null
  frequency: number | null; frequency_from_type: boolean; last_test_date: string | null; next_test_date: string | null
  objectives: {
    activities: { id: string; code: string; name: string; rto: number | null; rpo: number | null; criticality: string | null }[]
    systems: { id: string; code: string; name: string; rto: number | null; rpo: number | null; guaranteed_rto: number | null; guaranteed_rpo: number | null }[]
  }
  tests: { id: string; code: string; status: string; outcome: string | null; planned_date: string | null; executed_date: string | null }[]
}

/** Piano di continuità: vigenza (dal documento), test, obiettivi dalla BIA vigente e team con i ruoli. */
export function PlanPanel({ meta, entity }: { meta: EntityMeta; entity: Entity }) {
  const { t, i18n } = useTranslation()
  const date = (d: string | null) => (d ? new Date(`${d}T00:00:00`).toLocaleDateString(i18n.resolvedLanguage) : '—')
  const q = useQuery({ queryKey: ['plan-overview', entity.id, entity.version], queryFn: () => api<PlanOverview>(`/bcm/plans/${entity.id}/overview/`) })
  const d = q.data
  const overdue = !!d?.next_test_date && new Date(`${d.next_test_date}T00:00:00`) < new Date()
  return (
    <Stack gap="md">
      <Paper withBorder p="md" radius="md">
        <Title order={5} mb="xs">{t('continuity.validity')}</Title>
        <Row label={t('fields.continuity_plan.status')}>{d ? <StatusChip tone={d.status === 'current' ? 'ok' : 'neutral'} size="sm">{t(`states.continuity_plan.${d.status}`)}</StatusChip> : '—'}</Row>
        <Row label={t('fields.continuity_plan.document')}>
          {d?.document ? <Anchor component={Link} to={`/policies/documents?open=${d.document.id}`} size="sm">{d.document.code} {d.document.name}</Anchor> : <Text span c="dimmed">{t('continuity.noDocument')}</Text>}
        </Row>
        {d?.document && !d.document.current && <Notice tone="warn" role="status"><Text size="sm">{t('continuity.documentNotPublished')}</Text></Notice>}
      </Paper>
      <Paper withBorder p="md" radius="md">
        <Title order={5} mb="xs">{t('continuity.testingTitle')}</Title>
        <Row label={t('continuity.frequency')}>{d?.frequency ? t('continuity.everyMonths', { count: d.frequency }) + (d.frequency_from_type ? ` ${t('continuity.fromType')}` : '') : t('continuity.noFrequency')}</Row>
        <Row label={t('fields.continuity_plan.last_test_date')}>{date(d?.last_test_date ?? null)}</Row>
        <Row label={t('fields.continuity_plan.next_test_date')}>{date(d?.next_test_date ?? null)} {overdue && <StatusChip tone="critical" size="sm">{t('continuity.overdue')}</StatusChip>}{d && !d.last_test_date && d.status === 'current' && <StatusChip tone="warn" size="sm">{t('continuity.neverTested')}</StatusChip>}</Row>
        {d && d.tests.length > 0 && (
          <Table verticalSpacing="xs" mt="sm">
            <Table.Thead><Table.Tr><Table.Th>{t('continuity.test')}</Table.Th><Table.Th>{t('fields.continuity_test.planned_date')}</Table.Th><Table.Th>{t('fields.continuity_test.status')}</Table.Th><Table.Th>{t('fields.continuity_test.overall_outcome')}</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {d.tests.map((x) => (
                <Table.Tr key={x.id}>
                  <Table.Td><Anchor component={Link} to={`/bcm/tests?open=${x.id}`} size="sm">{x.code}</Anchor></Table.Td>
                  <Table.Td>{date(x.executed_date ?? x.planned_date)}</Table.Td>
                  <Table.Td>{t(`states.continuity_test.${x.status}`)}</Table.Td>
                  <Table.Td>{x.outcome ? <StatusChip tone={OUTCOME_TONE[x.outcome]} size="sm">{t(`fieldOptions.continuity_test.overall_outcome.${x.outcome}`)}</StatusChip> : '—'}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
      </Paper>
      <Paper withBorder p="md" radius="md">
        <Title order={5} mb="xs">{t('continuity.objectives')}</Title>
        <Text size="xs" c="dimmed" mb="xs">{t('continuity.objectivesHelp')}</Text>
        {d && d.objectives.activities.length + d.objectives.systems.length === 0 && <Text size="sm" c="dimmed">{t('continuity.noScope')}</Text>}
        {d && d.objectives.activities.length > 0 && (
          <Table verticalSpacing="xs">
            <Table.Thead><Table.Tr><Table.Th>{t('bcm.activity')}</Table.Th><Table.Th>{t('bcm.rtoReference')}</Table.Th><Table.Th>{t('bcm.rpo')}</Table.Th><Table.Th>{t('bcm.ownCriticality')}</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>{d.objectives.activities.map((a) => (
              <Table.Tr key={a.id}><Table.Td>{a.code} {a.name}</Table.Td><Table.Td>{formatDuration(a.rto, t)}</Table.Td><Table.Td>{formatDuration(a.rpo, t)}</Table.Td><Table.Td><BiaChip code={a.criticality} /></Table.Td></Table.Tr>
            ))}</Table.Tbody>
          </Table>
        )}
        {d && d.objectives.systems.length > 0 && (
          <Table verticalSpacing="xs" mt="sm">
            <Table.Thead><Table.Tr><Table.Th>{t('bcm.system')}</Table.Th><Table.Th>{t('continuity.targetRto')}</Table.Th><Table.Th>{t('continuity.targetRpo')}</Table.Th><Table.Th>{t('fields.system.recovery_time_guaranteed')}</Table.Th><Table.Th>{t('fields.system.rpo_guaranteed')}</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>{d.objectives.systems.map((s) => (
              <Table.Tr key={s.id}><Table.Td>{s.code} {s.name}</Table.Td><Table.Td>{formatDuration(s.rto, t)}</Table.Td><Table.Td>{formatDuration(s.rpo, t)}</Table.Td><Table.Td>{formatDuration(s.guaranteed_rto, t)}</Table.Td><Table.Td>{formatDuration(s.guaranteed_rpo, t)}</Table.Td></Table.Tr>
            ))}</Table.Tbody>
          </Table>
        )}
      </Paper>
      <TeamEditor meta={meta} entity={entity} />
    </Stack>
  )
}

function TeamEditor({ meta, entity }: { meta: EntityMeta; entity: Entity }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const canEdit = meta.permissions.includes('edit')
  const people = useQuery({ queryKey: ['people-all'], queryFn: () => api<Page<Entity>>('/inventory/people/?page_size=200'), staleTime: 60_000 })
  const [team, setTeam] = useState<{ person: string; role: string }[]>(() => ((entity.fields.team ?? []) as { person: string; role: string }[]).map((m) => ({ person: m.person, role: m.role ?? '' })))
  const [error, setError] = useState<string | null>(null)
  const save = useMutation({
    mutationFn: () => api(`${meta.path}/${entity.id}/`, { method: 'PATCH', body: { fields: { team: team.filter((m) => m.person) }, version: entity.version } }),
    onSuccess: () => { setError(null); void qc.invalidateQueries({ queryKey: ['entity', meta.key] }); void qc.invalidateQueries({ queryKey: ['plan-overview'] }); notifications.show({ color: 'green', message: t('entity.saved') }) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const opts = (people.data?.results ?? []).map((p) => ({ value: p.id, label: p.name }))
  return (
    <Paper withBorder p="md" radius="md">
      <Group justify="space-between" mb="xs">
        <Title order={5}>{t('continuity.team')}</Title>
        {canEdit && <Button size="xs" variant="default" leftSection={<IconPlus size={14} />} onClick={() => setTeam([...team, { person: '', role: '' }])}>{t('continuity.addMember')}</Button>}
      </Group>
      <Text size="xs" c="dimmed" mb="xs">{t('continuity.teamHelp')}</Text>
      {team.length === 0 && <Text size="sm" c="dimmed">{t('continuity.noTeam')}</Text>}
      <Stack gap="xs">
        {team.map((m, i) => (
          <Group key={i} align="flex-end" wrap="nowrap">
            <Select label={t('continuity.person')} searchable disabled={!canEdit} data={opts} value={m.person || null} onChange={(v) => setTeam(team.map((x, j) => (j === i ? { ...x, person: v ?? '' } : x)))} style={{ flex: 1 }} />
            <TextInput label={t('continuity.role')} disabled={!canEdit} maxLength={100} value={m.role} onChange={(e) => setTeam(team.map((x, j) => (j === i ? { ...x, role: e.currentTarget.value } : x)))} style={{ flex: 1 }} />
            {canEdit && <ActionIcon variant="subtle" color="red" aria-label={t('continuity.removeMember')} onClick={() => setTeam(team.filter((_, j) => j !== i))}><IconTrash size={16} /></ActionIcon>}
          </Group>
        ))}
      </Stack>
      {error && <Text c="red" size="sm" mt="sm" role="alert">{error}</Text>}
      {canEdit && <Group mt="md"><Button loading={save.isPending} onClick={() => save.mutate()}>{t('common.save')}</Button></Group>}
    </Paper>
  )
}

// --- test ------------------------------------------------------------------------------------------------------------------------
interface Item { id: string; kind: string; code: string; name: string; expected_rto: number | null; expected_rpo: number | null; measured_recovery: number | null; measured_data_loss: number | null; outcome: string | null; notes: string; proposal_applied: boolean; version: number }
interface TestOverview {
  status: string; items: Item[]; missing: string[]; findings_handled: boolean; can_apply: boolean
  actions: { id: string; code: string; name: string; status: string; due_date: string | null }[]
  proposals: { item: string; system: string; code: string; name: string; changes: Record<string, { from: number | null; to: number | null }> }[]
}

/** Esecuzione del test: risultati misurati per voce, rilievi → azioni di rimedio, proposte sui sistemi (da confermare). */
export function TestPanel({ meta, entity }: { meta: EntityMeta; entity: Entity }) {
  const { t, i18n } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['test-overview', entity.id, entity.version], queryFn: () => api<TestOverview>(`/bcm/tests/${entity.id}/overview/`) })
  const d = q.data
  const locked = !d || ['closed', 'cancelled'].includes(d.status) || !meta.permissions.includes('edit')
  const refresh = () => { void qc.invalidateQueries({ queryKey: ['test-overview'] }); void qc.invalidateQueries({ queryKey: ['entity', meta.key] }) }
  const [edits, setEdits] = useState<Record<string, Partial<Item>>>({})
  const [error, setError] = useState<string | null>(null)
  const saveAll = useMutation({
    mutationFn: async () => {
      for (const [id, patch] of Object.entries(edits)) {
        const item = d!.items.find((i) => i.id === id)!
        await api(`/bcm/test-items/${id}/`, { method: 'PATCH', body: { version: item.version, fields: patch } })
      }
    },
    onSuccess: () => { setEdits({}); setError(null); refresh(); notifications.show({ color: 'green', message: t('entity.saved') }) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const apply = useMutation({
    mutationFn: (items: string[]) => api('/bcm/tests/' + entity.id + '/apply-proposals/', { method: 'POST', body: { items } }),
    onSuccess: () => { refresh(); void qc.invalidateQueries({ queryKey: ['entities', 'system'] }); notifications.show({ color: 'green', message: t('continuity.proposalApplied') }) },
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })
  const [action, setAction] = useState({ title: '', due: null as string | null })
  const addAction = useMutation({
    mutationFn: () => api(`/bcm/tests/${entity.id}/actions/`, { method: 'POST', body: { title: action.title, due_date: action.due } }),
    onSuccess: () => { setAction({ title: '', due: null }); refresh(); notifications.show({ color: 'green', message: t('continuity.actionCreated') }) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const val = (i: Item, k: keyof Item) => (edits[i.id]?.[k] !== undefined ? edits[i.id][k] : i[k])
  const set = (i: Item, patch: Partial<Item>) => setEdits((e) => ({ ...e, [i.id]: { ...e[i.id], ...patch } }))
  return (
    <Stack gap="md">
      {d && d.items.length === 0 && <EmptyState title={t('continuity.noItemsTitle')} text={t('continuity.noItemsText')} />}
      {d && d.items.length > 0 && (
        <Paper withBorder p="md" radius="md">
          <Title order={5} mb="xs">{t('continuity.results')}</Title>
          <Text size="xs" c="dimmed" mb="sm">{t('continuity.resultsHelp')}</Text>
          <Stack gap="md">
            {d.items.map((i) => {
              const over = i.expected_rto !== null && (val(i, 'measured_recovery') as number | null) !== null && (val(i, 'measured_recovery') as number) > i.expected_rto
              return (
                <Paper key={i.id} withBorder p="sm" radius="md">
                  <Stack gap="xs">
                    <Group justify="space-between">
                      <Text fw={600} size="sm">{i.code} {i.name}</Text>
                      <Text size="xs" c="dimmed">{t(`continuity.kind.${i.kind}`)} · {t('continuity.expected', { rto: formatDuration(i.expected_rto, t), rpo: formatDuration(i.expected_rpo, t) })}</Text>
                    </Group>
                    <Group align="flex-start" grow>
                      <DurationField label={t('fields.continuity_test_item.measured_recovery')} disabled={locked} value={val(i, 'measured_recovery') as number | null} onChange={(v) => set(i, { measured_recovery: v })} />
                      <DurationField label={t('fields.continuity_test_item.measured_data_loss')} disabled={locked} value={val(i, 'measured_data_loss') as number | null} onChange={(v) => set(i, { measured_data_loss: v })} />
                      <Select label={t('fields.continuity_test_item.outcome')} disabled={locked} clearable value={(val(i, 'outcome') as string | null) ?? null} onChange={(v) => set(i, { outcome: v })}
                        data={['passed', 'failed'].map((o) => ({ value: o, label: t(`fieldOptions.continuity_test_item.outcome.${o}`) }))} />
                    </Group>
                    {over && <Text size="sm" c="red" role="status">{t('continuity.overRto')}</Text>}
                    <Textarea label={t('fields.continuity_test_item.notes')} disabled={locked} autosize minRows={1} value={(val(i, 'notes') as string) ?? ''} onChange={(e) => set(i, { notes: e.currentTarget.value })} />
                  </Stack>
                </Paper>
              )
            })}
          </Stack>
          {error && <Text c="red" size="sm" mt="sm" role="alert">{error}</Text>}
          {!locked && <Group mt="md"><Button loading={saveAll.isPending} disabled={Object.keys(edits).length === 0} onClick={() => saveAll.mutate()}>{t('continuity.saveResults')}</Button></Group>}
          {d.status === 'in_progress' && d.missing.length > 0 && <Notice tone="info" role="status"><Text size="sm">{t('continuity.toExecute')} {d.missing.map((m) => t(`continuity.missing.${m}`)).join('; ')}</Text></Notice>}
        </Paper>
      )}
      <Paper withBorder p="md" radius="md">
        <Title order={5} mb="xs">{t('continuity.findings')}</Title>
        <Text size="xs" c="dimmed" mb="xs">{t('continuity.findingsHelp')}</Text>
        {d && d.status === 'executed' && !d.findings_handled && <Notice tone="warn" role="status"><Text size="sm">{t('continuity.findingsPending')}</Text></Notice>}
        {d && d.actions.length === 0 && <Text size="sm" c="dimmed">{t('continuity.noActions')}</Text>}
        {d?.actions.map((a) => (
          <Group key={a.id} gap="xs"><Anchor component={Link} to={`/tasks/actions?open=${a.id}`} size="sm">{a.code} {a.name}</Anchor><Text size="xs" c="dimmed">{t(`states.action.${a.status}`, { defaultValue: a.status })}{a.due_date ? ` · ${new Date(`${a.due_date}T00:00:00`).toLocaleDateString(i18n.resolvedLanguage)}` : ''}</Text></Group>
        ))}
        {!locked && (
          <Group align="flex-end" mt="sm">
            <TextInput label={t('continuity.actionTitle')} w={320} maxLength={300} value={action.title} onChange={(e) => setAction({ ...action, title: e.currentTarget.value })} />
            <DateField label={t('continuity.actionDue')} value={action.due} onChange={(v) => setAction({ ...action, due: v })} />
            <Button variant="default" loading={addAction.isPending} disabled={!action.title.trim()} onClick={() => addAction.mutate()}>{t('continuity.createAction')}</Button>
          </Group>
        )}
      </Paper>
      {d && d.proposals.length > 0 && (
        <Paper withBorder p="md" radius="md">
          <Title order={5} mb="xs">{t('continuity.proposals')}</Title>
          <Text size="xs" c="dimmed" mb="xs">{t('continuity.proposalsHelp')}</Text>
          <Table verticalSpacing="xs">
            <Table.Thead><Table.Tr><Table.Th>{t('bcm.system')}</Table.Th><Table.Th>{t('continuity.change')}</Table.Th><Table.Th /></Table.Tr></Table.Thead>
            <Table.Tbody>
              {d.proposals.map((p) => (
                <Table.Tr key={p.item}>
                  <Table.Td>{p.code} {p.name}</Table.Td>
                  <Table.Td>{Object.entries(p.changes).map(([k, v]) => `${t(`fields.system.${k}`)}: ${formatDuration(v.from, t)} → ${formatDuration(v.to, t)}`).join('; ')}</Table.Td>
                  <Table.Td>{d.can_apply && <Button size="xs" variant="default" loading={apply.isPending} aria-label={t('continuity.applyFor', { name: p.name })} onClick={() => apply.mutate([p.item])}>{t('continuity.apply')}</Button>}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Paper>
      )}
    </Stack>
  )
}

// --- programma annuale -----------------------------------------------------------------------------------------------------------
interface ProgramOverview {
  year: number
  tests: { id: string; code: string; type: string; status: string; outcome: string | null; planned_date: string | null; executed_date: string | null }[]
  proposals: { id: string; code: string; name: string; last_test_date: string | null; next_test_date: string | null; overdue: boolean; never_tested: boolean }[]
}

/** Programma annuale dei test: calendario e piani da testare (proposti dalla scadenza del prossimo test). */
export function TestProgramPanel({ meta, entity }: { meta: EntityMeta; entity: Entity }) {
  const { t, i18n } = useTranslation()
  const qc = useQueryClient()
  const typeLabel = useCatalogLabel('continuity_test_types')
  const label = useLabel()
  const types = useCatalog('continuity_test_types')
  const q = useQuery({ queryKey: ['program-overview', entity.id], queryFn: () => api<ProgramOverview>(`/bcm/test-programs/${entity.id}/overview/`) })
  const [planning, setPlanning] = useState<{ id: string; name: string } | null>(null)
  const [type, setType] = useState<string | null>(null)
  const [when, setWhen] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const create = useMutation({
    mutationFn: () => api(`/bcm/test-programs/${entity.id}/plan-test/`, { method: 'POST', body: { plan: planning!.id, test_type: type, planned_date: when } }),
    onSuccess: () => { setPlanning(null); setType(null); setWhen(null); setError(null); void qc.invalidateQueries({ queryKey: ['program-overview'] }); void qc.invalidateQueries({ queryKey: ['entities', 'continuity_test'] }); notifications.show({ color: 'green', message: t('continuity.testPlanned') }) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const d = q.data
  const date = (x: string | null) => (x ? new Date(`${x}T00:00:00`).toLocaleDateString(i18n.resolvedLanguage) : t('continuity.noDate'))
  return (
    <Stack gap="md">
      <Paper withBorder p="md" radius="md">
        <Title order={5} mb="xs">{t('continuity.calendar')}</Title>
        {d && d.tests.length === 0 && <Text size="sm" c="dimmed">{t('continuity.noTests')}</Text>}
        {d && d.tests.length > 0 && (
          <Table verticalSpacing="xs">
            <Table.Thead><Table.Tr><Table.Th>{t('fields.continuity_test.planned_date')}</Table.Th><Table.Th>{t('continuity.test')}</Table.Th><Table.Th>{t('fields.continuity_test.test_type')}</Table.Th><Table.Th>{t('fields.continuity_test.status')}</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>{d.tests.map((x) => (
              <Table.Tr key={x.id}>
                <Table.Td>{date(x.executed_date ?? x.planned_date)}</Table.Td>
                <Table.Td><Anchor component={Link} to={`/bcm/tests?open=${x.id}`} size="sm">{x.code}</Anchor></Table.Td>
                <Table.Td>{typeLabel(x.type)}</Table.Td>
                <Table.Td>{t(`states.continuity_test.${x.status}`)}{x.outcome ? ` · ${t(`fieldOptions.continuity_test.overall_outcome.${x.outcome}`)}` : ''}</Table.Td>
              </Table.Tr>
            ))}</Table.Tbody>
          </Table>
        )}
      </Paper>
      <Paper withBorder p="md" radius="md">
        <Title order={5} mb="xs">{t('continuity.toTest', { year: d?.year ?? '' })}</Title>
        <Text size="xs" c="dimmed" mb="xs">{t('continuity.toTestHelp')}</Text>
        {d && d.proposals.length === 0 && <Text size="sm" c="dimmed">{t('continuity.nothingToTest')}</Text>}
        {d && d.proposals.length > 0 && (
          <Table verticalSpacing="xs">
            <Table.Thead><Table.Tr><Table.Th>{t('continuity.plan')}</Table.Th><Table.Th>{t('fields.continuity_plan.last_test_date')}</Table.Th><Table.Th>{t('fields.continuity_plan.next_test_date')}</Table.Th><Table.Th /></Table.Tr></Table.Thead>
            <Table.Tbody>{d.proposals.map((p) => (
              <Table.Tr key={p.id}>
                <Table.Td><Anchor component={Link} to={`/bcm/plans?open=${p.id}`} size="sm">{p.code} {p.name}</Anchor></Table.Td>
                <Table.Td>{p.never_tested ? <StatusChip tone="warn" size="sm">{t('continuity.neverTested')}</StatusChip> : date(p.last_test_date)}</Table.Td>
                <Table.Td>{date(p.next_test_date)} {p.overdue && <StatusChip tone="critical" size="sm">{t('continuity.overdue')}</StatusChip>}</Table.Td>
                <Table.Td>{meta.permissions.includes('edit') && <Button size="xs" variant="default" aria-label={t('continuity.planFor', { name: p.name })} onClick={() => setPlanning({ id: p.id, name: p.name })}>{t('continuity.planTest')}</Button>}</Table.Td>
              </Table.Tr>
            ))}</Table.Tbody>
          </Table>
        )}
      </Paper>
      <Modal opened={!!planning} onClose={() => setPlanning(null)} closeButtonProps={{ 'aria-label': t('common.close') }} title={t('continuity.planTest')} centered>
        <Stack>
          <Text size="sm">{planning?.name}</Text>
          <Select label={t('fields.continuity_test.test_type')} required value={type} onChange={setType} data={(types.data?.items ?? []).map((i) => ({ value: i.code, label: label(i.labels, i.code) }))} />
          <DateField label={t('fields.continuity_test.planned_date')} value={when} onChange={setWhen} />
          {error && <Text c="red" size="sm" role="alert">{error}</Text>}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setPlanning(null)}>{t('common.cancel')}</Button>
            <Button loading={create.isPending} disabled={!type} onClick={() => create.mutate()}>{t('continuity.planDo')}</Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}

