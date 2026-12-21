import { Alert, Anchor, Button, Group, Modal, Paper, Select, Stack, Table, Text, TextInput, Textarea, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type Entity, type EntityMeta, type Page } from '../../api'
import { useCatalog } from '../../catalogs'
import { errorMessage } from '../../errors'
import { useLabel, useMeta } from '../../meta'
import { DateField } from '../DateField'
import { EntityDrawer } from '../entity/EntityDrawer'
import { CountdownChip, type NRow } from '../incidents/common'
import { Notice } from '../ui/Notice'
import { StatusChip, type Tone } from '../ui/StatusChip'

/** Avvisi di coerenza di un trattamento (non bloccanti) e DPIA collegate. */
export function ProcessingPanel({ meta, entity }: { meta: EntityMeta; entity: Entity }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['processing-checks', entity.id], queryFn: () => api<{ checks: { code: string; contracts?: string[]; date?: string }[]; dpias: { id: string; status: string }[] }>(`/privacy/processing/${entity.id}/checks/`) })
  const dmeta = useMeta().data?.find((m) => m.key === 'dpia')
  const [creating, setCreating] = useState(false)
  const checks = q.data?.checks ?? []
  return (
    <Stack gap="lg">
      <Paper withBorder p="md" radius="md">
        <Stack gap="xs">
          <Title order={5}>{t('privacy.checks')}</Title>
          <Text size="xs" c="dimmed">{t('privacy.checksHelp')}</Text>
          {q.data && checks.length === 0 && <Text size="sm">{t('privacy.checksOk')}</Text>}
          {checks.map((c) => (
            <Notice key={c.code} tone="warn" role="status">
              <Text size="sm">{t(`privacy.check.${c.code}`)}{c.contracts ? `: ${c.contracts.join(', ')}` : ''}{c.date ? ` (${c.date})` : ''}</Text>
            </Notice>
          ))}
        </Stack>
      </Paper>
      <Paper withBorder p="md" radius="md">
        <Stack gap="xs">
          <Group justify="space-between">
            <Title order={5}>{t('entities.dpia')}</Title>
            {dmeta?.permissions.includes('create') && meta.permissions.includes('edit') && <Button size="xs" variant="light" onClick={() => setCreating(true)}>{t('privacy.newDpia')}</Button>}
          </Group>
          {q.data && q.data.dpias.length === 0 && <Text size="sm" c="dimmed">{t('privacy.noDpia')}</Text>}
          {q.data?.dpias.map((d) => (
            <Group key={d.id} gap="sm">
              <Anchor component={Link} to={`/privacy/dpias?open=${d.id}`} size="sm" underline="always">{t('entities.dpia')}</Anchor>
              <Text size="xs" c="dimmed">{t(`states.dpia.${d.status}`)}</Text>
            </Group>
          ))}
        </Stack>
      </Paper>
      {creating && dmeta && <EntityDrawer meta={dmeta} id="new" initialFields={{ processing: { id: entity.id, name: entity.name } }} onClose={() => { setCreating(false); void qc.invalidateQueries({ queryKey: ['processing-checks', entity.id] }) }} />}
    </Stack>
  )
}

interface DpiaOverview {
  levels: { code: string; value: number }[]
  risks: { id: string; name: string; score: number | null; band: string; residual_score: number | null; residual_band: string }[]
  questionnaire: { id: string; status: string; score: number | null; max_score: number | null; outcome: { code?: string } } | null
  actions: { id: string; code: string; name: string; status: string }[]
}

function BandCell({ code, score }: { code: string; score: number | null }) {
  const label = useLabel()
  const cat = useCatalog('dpia_bands', false)
  if (score === null) return <>—</>
  const item = cat.data?.items.find((i) => i.code === code)
  return <StatusChip tone={((item?.data?.tone as Tone) ?? 'neutral')} size="sm">{score} · {item ? label(item.labels, code) : code}</StatusChip>
}

/** DPIA: questionario di valutazione (template «dpia»), rischi per gli interessati con residuo, misure → azioni. */
export function DpiaPanel({ meta, entity }: { meta: EntityMeta; entity: Entity }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const metas = useMeta().data ?? []
  const rmeta = metas.find((m) => m.key === 'dpia_risk')
  const closed = entity.fields.status === 'concluded'
  const q = useQuery({ queryKey: ['dpia-overview', entity.id], queryFn: () => api<DpiaOverview>(`/privacy/dpias/${entity.id}/overview/`) })
  const tpls = useQuery({ queryKey: ['dpia-templates'], retry: false, queryFn: () => api<Page<Entity>>('/questionnaires/templates/?f.usage=dpia&page_size=100') })
  const [tpl, setTpl] = useState<string | null>(null)
  const [editing, setEditing] = useState<string | null>(null)
  const [title, setTitle] = useState('')
  const [due, setDue] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const refresh = () => { void qc.invalidateQueries({ queryKey: ['dpia-overview', entity.id] }); void qc.invalidateQueries({ queryKey: ['entity', 'dpia', entity.id] }) }
  const start = useMutation({
    mutationFn: () => api<{ response: string }>(`/privacy/dpias/${entity.id}/questionnaire/`, { method: 'POST', body: { template: tpl } }),
    onSuccess: refresh, onError: (e) => setError(errorMessage(t, e)),
  })
  const add = useMutation({
    mutationFn: () => api(`/privacy/dpias/${entity.id}/actions/`, { method: 'POST', body: { title, due_date: due } }),
    onSuccess: () => { setTitle(''); setDue(null); setError(null); refresh(); void qc.invalidateQueries({ queryKey: ['actions'] }) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const d = q.data
  return (
    <Stack gap="lg">
      {error && <Alert color="red" role="alert" withCloseButton closeButtonLabel={t('common.close')} onClose={() => setError(null)}>{error}</Alert>}
      <Paper withBorder p="md" radius="md">
        <Stack gap="xs">
          <Title order={5}>{t('privacy.questionnaire')}</Title>
          {d?.questionnaire ? (
            <Group gap="sm">
              <Anchor component={Link} to={`/questionnaires/responses/${d.questionnaire.id}`} size="sm" underline="always">{t('privacy.openQuestionnaire')}</Anchor>
              <Text size="xs" c="dimmed">{t(`states.questionnaire_response.${d.questionnaire.status}`)}{d.questionnaire.max_score ? ` · ${d.questionnaire.score}/${d.questionnaire.max_score}` : ''}</Text>
            </Group>
          ) : closed ? <Text size="sm" c="dimmed">{t('privacy.noQuestionnaire')}</Text> : (
            <Group align="flex-end" gap="xs">
              <Select label={t('privacy.template')} description={t('privacy.templateHelp')} w={320} value={tpl} onChange={setTpl} data={(tpls.data?.results ?? []).map((x) => ({ value: String(x.fields.code), label: `${x.fields.code} · ${x.name}` }))} />
              <Button size="xs" disabled={!tpl} loading={start.isPending} onClick={() => start.mutate()}>{t('privacy.startQuestionnaire')}</Button>
            </Group>
          )}
        </Stack>
      </Paper>
      <Paper withBorder p="md" radius="md">
        <Stack gap="xs">
          <Group justify="space-between">
            <Title order={5}>{t('privacy.risks')}</Title>
            {rmeta?.permissions.includes('create') && !closed && <Button size="xs" variant="light" onClick={() => setEditing('new')}>{t('privacy.newRisk')}</Button>}
          </Group>
          <Text size="xs" c="dimmed">{t('privacy.risksHelp')}</Text>
          {d && d.risks.length === 0 && <Text size="sm" c="dimmed">{t('privacy.noRisks')}</Text>}
          {d && d.risks.length > 0 && (
            <Table.ScrollContainer minWidth={520} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
              <Table verticalSpacing="xs">
                <Table.Thead><Table.Tr><Table.Th>{t('privacy.risk')}</Table.Th><Table.Th>{t('privacy.inherent')}</Table.Th><Table.Th>{t('privacy.residual')}</Table.Th></Table.Tr></Table.Thead>
                <Table.Tbody>
                  {d.risks.map((r) => (
                    <Table.Tr key={r.id}>
                      <Table.Td><Anchor component="button" type="button" size="sm" underline="always" ta="left" onClick={() => setEditing(r.id)}>{r.name}</Anchor></Table.Td>
                      <Table.Td><BandCell code={r.band} score={r.score} /></Table.Td>
                      <Table.Td><BandCell code={r.residual_band} score={r.residual_score} /></Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          )}
        </Stack>
      </Paper>
      <Paper withBorder p="md" radius="md">
        <Stack gap="xs">
          <Title order={5}>{t('privacy.measures')}</Title>
          {d?.actions.length ? d.actions.map((a) => <Anchor key={a.id} component={Link} to={`/tasks/actions?open=${a.id}`} size="sm" underline="always">{a.code} {a.name}</Anchor>) : <Text size="sm" c="dimmed">{t('privacy.noMeasures')}</Text>}
          {meta.permissions.includes('edit') && !closed && (
            <Group align="flex-end" gap="xs">
              <TextInput label={t('privacy.newMeasure')} w={320} maxLength={300} value={title} onChange={(e) => setTitle(e.currentTarget.value)} />
              <DateField label={t('fields.action.due_date')} value={due} onChange={setDue} />
              <Button size="xs" disabled={!title.trim()} loading={add.isPending} onClick={() => add.mutate()}>{t('privacy.createMeasure')}</Button>
            </Group>
          )}
        </Stack>
      </Paper>
      {editing && rmeta && <EntityDrawer meta={rmeta} id={editing} initialFields={editing === 'new' ? { dpia: { id: entity.id, name: entity.name } } : undefined} onClose={() => { setEditing(null); refresh() }} />}
    </Stack>
  )
}

/** Violazione: countdown GDPR dell'incidente collegato (un solo countdown), decisioni e link all'incidente. */
export function BreachPanel({ entity }: { entity: Entity }) {
  const { t } = useTranslation()
  const label = useLabel()
  const q = useQuery({ queryKey: ['breach-overview', entity.id], refetchInterval: 60_000, queryFn: () => api<{ incident: { id: string; name: string } | null; gdpr_step: (NRow & { label: { it?: string; en?: string } }) | null }>(`/privacy/breaches/${entity.id}/overview/`) })
  const d = q.data
  return (
    <Stack gap="lg">
      <Paper withBorder p="md" radius="md">
        <Stack gap="xs">
          <Title order={5}>{t('privacy.incident')}</Title>
          {d?.incident ? <Anchor component={Link} to={`/incidents/incidents?open=${d.incident.id}`} size="sm" underline="always">{d.incident.name}</Anchor> : <Text size="sm" c="dimmed">{t('privacy.manualBreach')}</Text>}
        </Stack>
      </Paper>
      {d?.gdpr_step && (
        <Paper withBorder p="md" radius="md">
          <Stack gap="xs">
            <Title order={5}>{label(d.gdpr_step.label, d.gdpr_step.step)}</Title>
            <Group gap="sm"><Text size="sm">{d.gdpr_step.due_at ? new Date(d.gdpr_step.due_at).toLocaleString() : ''}</Text><CountdownChip row={d.gdpr_step} /></Group>
            <Text size="xs" c="dimmed">{t('privacy.sameCountdown')}</Text>
          </Stack>
        </Paper>
      )}
      <Notice tone="info" role="status"><Text size="sm">{t('privacy.breachHelp')}</Text></Notice>
    </Stack>
  )
}

/** Richiesta: termine con countdown e proroga motivata (una sola). */
export function RequestPanel({ meta, entity }: { meta: EntityMeta; entity: Entity }) {
  const { t, i18n } = useTranslation()
  const qc = useQueryClient()
  const f = entity.fields
  const open = f.status === 'received' || f.status === 'in_progress'
  const [ext, setExt] = useState(false)
  const [reason, setReason] = useState('')
  const [error, setError] = useState<string | null>(null)
  const extend = useMutation({
    mutationFn: () => api('/privacy/requests/' + entity.id + '/extend/', { method: 'POST', body: { reason } }),
    onSuccess: () => { setExt(false); setReason(''); setError(null); notifications.show({ color: 'green', message: t('privacy.extended') }); void qc.invalidateQueries({ queryKey: ['entity', 'data_subject_request', entity.id] }) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const due = f.due_date ? new Date(`${String(f.due_date)}T23:59:59`) : null
  const days = due ? Math.ceil((due.getTime() - Date.now()) / 86400000) : null
  const tone: Tone = !open ? 'neutral' : days !== null && days < 0 ? 'critical' : days !== null && days <= 5 ? 'warn' : 'info'
  return (
    <Stack gap="lg">
      <Paper withBorder p="md" radius="md">
        <Stack gap="xs">
          <Title order={5}>{t('privacy.deadline')}</Title>
          <Group gap="sm">
            <Text size="sm">{due ? due.toLocaleDateString(i18n.resolvedLanguage) : '—'}</Text>
            {open && days !== null && <StatusChip tone={tone} size="sm">{days < 0 ? t('privacy.overdueDays', { count: -days }) : t('privacy.daysLeft', { count: days })}</StatusChip>}
            {f.extended ? <StatusChip tone="neutral" size="sm">{t('privacy.extendedChip')}</StatusChip> : null}
          </Group>
          {f.extended ? <Text size="sm" c="dimmed">{String(f.extension_reason ?? '')}</Text> : null}
          <Text size="xs" c="dimmed">{t('privacy.deadlineHelp')}</Text>
          {open && !f.extended && meta.permissions.includes('transition') && <Group><Button size="xs" variant="default" onClick={() => setExt(true)}>{t('privacy.extend')}</Button></Group>}
        </Stack>
      </Paper>
      <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened={ext} onClose={() => setExt(false)} title={t('privacy.extend')} centered>
        <Stack gap="sm">
          <Text size="sm" c="dimmed">{t('privacy.extendHelp')}</Text>
          <Textarea label={t('privacy.extensionReason')} required autosize minRows={3} value={reason} onChange={(e) => setReason(e.currentTarget.value)} data-autofocus />
          {error && <Alert color="red" role="alert">{error}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setExt(false)}>{t('common.cancel')}</Button>
            <Button loading={extend.isPending} disabled={!reason.trim()} onClick={() => extend.mutate()}>{t('privacy.extend')}</Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  )
}
