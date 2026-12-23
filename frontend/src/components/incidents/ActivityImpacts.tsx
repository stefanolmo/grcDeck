import { Alert, Button, Group, Paper, Select, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { TFunction } from 'i18next'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type Entity, type EntityMeta, type Page } from '../../api'
import { formatDuration } from '../../duration'
import { errorMessage } from '../../errors'
import { DateTimeField } from '../DateTimeField'
import { Notice } from '../ui/Notice'
import { StatusChip } from '../ui/StatusChip'
import { fmtDuration, useNow } from './common'

interface Proposal { impact: string; activity: string; rto: number; breach_at: string; awareness_at: string; rationale: string }

/** Attività e servizi impattati (§10.5): RTO applicabile, countdown «superamento RTO tra…» e proposta di incidente significativo NIS. */
export function ActivityImpacts({ meta, entity }: { meta: EntityMeta; entity: Entity }) {
  const { t, i18n } = useTranslation()
  const qc = useQueryClient()
  const now = useNow()
  const lang = i18n.resolvedLanguage
  const canEdit = meta.permissions.includes('edit') && entity.fields.status !== 'closed'
  const list = useQuery({ queryKey: ['incident-impacts', entity.id], refetchInterval: 60_000, queryFn: () => api<Page<Entity>>(`/incidents/activity-impacts/?page_size=100&f.incident=${entity.id}`) })
  const acts = useQuery({ queryKey: ['impact-activities'], enabled: canEdit, staleTime: 60_000, queryFn: () => api<Page<Entity>>('/inventory/activities/?page_size=200') })
  const sugg = useQuery({ queryKey: ['impact-suggestions', entity.id, list.data?.count], enabled: canEdit, retry: false, queryFn: () => api<{ results: { id: string; code: string; name: string; rto_reference: number | null; via: string[] }[] }>(`/incidents/incidents/${entity.id}/impact-suggestions/`) })
  const [activity, setActivity] = useState<string | null>(null)
  const [start, setStart] = useState<string | null>(null)
  const [end, setEnd] = useState<string | null>(null)
  const [notes, setNotes] = useState('')
  const [error, setError] = useState<string | null>(null)
  const refresh = () => {
    for (const k of ['incident-impacts', 'impact-suggestions', 'incident-overview']) void qc.invalidateQueries({ queryKey: [k] })
    void qc.invalidateQueries({ queryKey: ['entity', 'incident'] })
  }
  const add = useMutation({
    mutationFn: () => api('/incidents/activity-impacts/', { method: 'POST', body: { fields: { incident: entity.id, activity, outage_start: start, outage_end: end, notes } } }),
    onSuccess: () => { setActivity(null); setStart(null); setEnd(null); setNotes(''); setError(null); refresh() },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const patch = useMutation({
    mutationFn: ({ i, fields }: { i: Entity; fields: Record<string, unknown> }) => api(`/incidents/activity-impacts/${i.id}/`, { method: 'PATCH', body: { fields, version: i.version } }),
    onSuccess: refresh,
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })
  const remove = useMutation({
    mutationFn: (i: Entity) => api(`/incidents/activity-impacts/${i.id}/`, { method: 'DELETE' }),
    onSuccess: refresh,
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })
  const decide = useMutation({
    mutationFn: (action: 'apply' | 'dismiss') => api(`/incidents/incidents/${entity.id}/rto-proposal/`, { method: 'POST', body: { action } }),
    onSuccess: (_, action) => { refresh(); notifications.show({ color: 'green', message: t(action === 'apply' ? 'incidents.impacts.applied' : 'incidents.impacts.dismissed') }) },
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })
  const proposal = ((entity.fields.rto_proposal ?? {}) as { proposal?: Proposal }).proposal
  const when = (x: unknown) => (x ? new Date(String(x)).toLocaleString(lang) : '—')

  const status = (i: Entity) => {
    const rto = i.fields.applicable_rto as number | null
    const ongoing = !i.fields.outage_end
    const breachAt = i.fields.rto_breach_at ? new Date(String(i.fields.rto_breach_at)).getTime() : null
    if (!rto) return <StatusChip tone="neutral" size="sm">{t('incidents.impacts.noRto')}</StatusChip>
    if (i.fields.rto_breached) return <StatusChip tone="critical" size="sm">{t('incidents.impacts.breached')}</StatusChip>
    if (ongoing && breachAt) {
      const left = (breachAt - now) / 1000
      return <StatusChip tone={left <= 1800 ? 'critical' : left <= 3600 * 2 ? 'warn' : 'info'} size="sm">{left <= 0 ? t('incidents.impacts.breached') : t('incidents.impacts.breachIn', { time: fmtDuration(left, t) })}</StatusChip>
    }
    return <StatusChip tone="ok" size="sm">{t('incidents.impacts.withinRto')}</StatusChip>
  }

  return (
    <Stack gap="md">
      {proposal && !entity.fields.significant_nis && (
        <Notice tone="critical" role="alert">
          <Text size="sm" fw={600}>{t('incidents.impacts.proposalTitle')}</Text>
          <Text size="sm">{proposal.rationale} {t('incidents.impacts.proposalAwareness', { date: when(proposal.awareness_at) })}</Text>
          {canEdit && (
            <Group gap="xs" mt="xs">
              <Button size="xs" color="red" loading={decide.isPending} onClick={() => decide.mutate('apply')}>{t('incidents.impacts.apply')}</Button>
              <Button size="xs" variant="default" loading={decide.isPending} onClick={() => decide.mutate('dismiss')}>{t('incidents.impacts.dismiss')}</Button>
            </Group>
          )}
        </Notice>
      )}
      <Paper withBorder p="md" radius="md">
        <Stack gap="xs">
          <Title order={5}>{t('incidents.impacts.title')}</Title>
          <Text size="xs" c="dimmed">{t('incidents.impacts.help')}</Text>
          {list.data && list.data.results.length === 0 && <Text size="sm" c="dimmed">{t('incidents.impacts.none')}</Text>}
          {list.data && list.data.results.length > 0 && (
            <Table.ScrollContainer minWidth={760} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
              <Table verticalSpacing="xs">
                <Table.Thead><Table.Tr><Table.Th>{t('bcm.activity')}</Table.Th><Table.Th>{t('incidents.impacts.start')}</Table.Th><Table.Th>{t('incidents.impacts.end')}</Table.Th><Table.Th>{t('incidents.impacts.rto')}</Table.Th><Table.Th>{t('incidents.impacts.status')}</Table.Th><Table.Th /></Table.Tr></Table.Thead>
                <Table.Tbody>
                  {list.data.results.map((i) => (
                    <Table.Tr key={i.id}>
                      <Table.Td><Text component={Link} to={`/inventory/activities?open=${(i.fields.activity as { id: string }).id}`} size="sm">{i.name}</Text></Table.Td>
                      <Table.Td>{when(i.fields.outage_start)}</Table.Td>
                      <Table.Td>{i.fields.outage_end ? when(i.fields.outage_end) : <StatusChip tone="warn" size="sm">{t('incidents.impacts.ongoing')}</StatusChip>}</Table.Td>
                      <Table.Td>{formatDuration(i.fields.applicable_rto as number | null, t)}<Text size="xs" c="dimmed">{rtoBasis(i, t)}</Text></Table.Td>
                      <Table.Td>{status(i)}{i.fields.rto_breach_at ? <Text size="xs" c="dimmed">{t('incidents.impacts.breachAt', { date: when(i.fields.rto_breach_at) })}</Text> : null}</Table.Td>
                      <Table.Td>
                        {canEdit && (
                          <Group gap="xs" wrap="nowrap">
                            {!i.fields.outage_end && <Button size="compact-xs" variant="default" aria-label={t('incidents.impacts.endNowFor', { name: i.name })} onClick={() => patch.mutate({ i, fields: { outage_end: new Date().toISOString() } })}>{t('incidents.impacts.endNow')}</Button>}
                            <Button size="compact-xs" variant="subtle" color="red" aria-label={t('incidents.impacts.removeFor', { name: i.name })} onClick={() => remove.mutate(i)}>{t('entity.remove')}</Button>
                          </Group>
                        )}
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          )}
          {canEdit && (sugg.data?.results.length ?? 0) > 0 && (
            <Stack gap={4}>
              <Text size="sm" fw={600}>{t('incidents.impacts.suggestions')}</Text>
              <Text size="xs" c="dimmed">{t('incidents.impacts.suggestionsHelp')}</Text>
              <Group gap="xs">
                {sugg.data!.results.map((s) => (
                  <Button key={s.id} size="compact-xs" variant="default" aria-label={t('incidents.impacts.pick', { name: s.name })} onClick={() => setActivity(s.id)}>{s.code} {s.name}{s.rto_reference ? ` · RTO ${formatDuration(s.rto_reference, t)}` : ''}</Button>
                ))}
              </Group>
            </Stack>
          )}
          {canEdit && (
            <Stack gap="xs" mt="sm">
              <Group align="flex-start" grow>
                <Select label={t('bcm.activity')} searchable value={activity} onChange={setActivity} data={(acts.data?.results ?? []).filter((a) => a.fields.is_leaf !== false && a.fields.status !== 'dismessa').map((a) => ({ value: a.id, label: `${a.code} ${a.name}` }))} />
                <DateTimeField label={t('incidents.impacts.start')} required value={start} onChange={setStart} />
                <DateTimeField label={t('incidents.impacts.end')} description={t('incidents.impacts.endHelp')} value={end} onChange={setEnd} />
              </Group>
              <TextInput label={t('fields.incident_activity_impact.notes')} value={notes} onChange={(e) => setNotes(e.currentTarget.value)} />
              {error && <Alert color="red" role="alert">{error}</Alert>}
              <Group><Button size="xs" loading={add.isPending} disabled={!activity || !start} onClick={() => add.mutate()}>{t('incidents.impacts.add')}</Button></Group>
            </Stack>
          )}
        </Stack>
      </Paper>
    </Stack>
  )
}

function rtoBasis(i: Entity, t: TFunction): string {
  const b = (i.fields.rto_basis ?? {}) as { basis?: string; windows?: string[]; outside?: boolean }
  if (b.basis === 'single') return t('incidents.impacts.basisSingle')
  if (b.basis !== 'windows') return ''
  const parts = [...(b.windows ?? [])]
  if (b.outside) parts.push(t('incidents.impacts.basisOutside'))
  return parts.join(' + ')
}
