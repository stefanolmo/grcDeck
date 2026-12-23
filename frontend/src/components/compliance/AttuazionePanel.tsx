import { Alert, Anchor, Button, Group, Loader, Modal, NumberInput, Stack, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconInbox } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { api, type Entity, type EntityMeta } from '../../api'
import { useCatalog } from '../../catalogs'
import { errorMessage } from '../../errors'
import { useLabel, useMeta } from '../../meta'
import { DateField } from '../DateField'
import { EntityDrawer } from '../entity/EntityDrawer'
import { FieldValue } from '../entity/ModelFieldInput'
import { EmptyState } from '../ui/EmptyState'
import { StatusChip } from '../ui/StatusChip'
import { Notice } from '../ui/Notice'
import { StateChip } from '../tasks/common'

export interface ProcedureInfo {
  required: boolean
  state: 'missing' | 'draft' | 'current' | null
  documents: { id: string; code: string; name: string; status: string; current: boolean; procedure: boolean }[]
}
export const PROCEDURE_TONE = { missing: 'critical', draft: 'warn', current: 'ok' } as const

interface Attuazione {
  status_id: string | null
  actions: { id: string; code: string; name: string; status: string; due_date: string | null; verified_at: string | null }[]
  proposals: { id: string; code: string; name: string }[]
  procedure: ProcedureInfo
}

/** Scheda «Attuazione» di un requisito: stato GME, azioni collegate, proposte da azioni verificate. */
export function AttuazionePanel({ requirement }: { requirement: Entity }) {
  const { t } = useTranslation()
  const label = useLabel()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const metas = useMeta().data ?? []
  const statusMeta = metas.find((m) => m.key === 'requirement_status')
  const actionMeta = metas.find((m) => m.key === 'action')
  const weights = useCatalog('requirement_status_weights')
  const q = useQuery({ queryKey: ['attuazione', requirement.id], queryFn: () => api<Attuazione>(`/compliance/requirements/${requirement.id}/attuazione/`) })
  const [editing, setEditing] = useState<'new' | string | null>(null)
  const [creating, setCreating] = useState(false)
  const status = useQuery({
    queryKey: ['entity', 'requirement_status', q.data?.status_id], enabled: !!q.data?.status_id && !!statusMeta,
    queryFn: () => api<Entity>(`${statusMeta!.path}/${q.data!.status_id}/`),
  })
  if (q.isLoading || !statusMeta) return <Loader />
  const att = q.data!
  const canEditStatus = statusMeta.permissions.includes(att.status_id ? 'edit' : 'create')
  const stateLabel = (code: string | undefined) => label(weights.data?.items.find((i) => i.code === code)?.labels, code ?? '')
  const field = (n: string) => statusMeta.fields.find((f) => f.name === n)!
  const st = status.data
  return (
    <Stack gap="md">
      {att.proposals.length > 0 && (
        <Notice tone="warn" role="status">
          <Text fw={600} size="sm">{t('compliance.proposalTitle')}</Text>
          {att.proposals.map((p) => <Text key={p.id} size="sm">{t('compliance.proposalText', { code: p.code, name: p.name })}</Text>)}
        </Notice>
      )}
      {att.procedure.required && (
        <Stack gap={4}>
          <Title order={5}>{t('compliance.procedureTitle')}</Title>
          <Group gap="xs">
            <StatusChip tone={PROCEDURE_TONE[att.procedure.state ?? 'missing']} size="sm">{t(`compliance.procedureState.${att.procedure.state}`)}</StatusChip>
            <Text size="xs" c="dimmed">{t('compliance.procedureHelp')}</Text>
          </Group>
          {att.procedure.documents.map((d) => (
            <Group key={d.id} gap="xs">
              <Anchor component="button" type="button" size="sm" onClick={() => navigate(`/policies/documents?open=${d.id}`)}><Text span c="dimmed" size="xs" mr={6}>{d.code}</Text>{d.name}</Anchor>
              <Text size="xs" c="dimmed">{d.procedure ? t('compliance.procedureDoc') : t('compliance.notProcedureDoc')} · {d.current ? t('compliance.inForce') : t('compliance.notInForce')}</Text>
            </Group>
          ))}
          {att.procedure.state === 'missing' && <Text size="sm">{t('compliance.procedureMissingHow')}</Text>}
        </Stack>
      )}
      <Stack gap={4}>
        <Group justify="space-between">
          <Title order={5}>{t('compliance.statusTitle')}</Title>
          {canEditStatus && <Button size="xs" variant="default" onClick={() => setEditing(att.status_id ?? 'new')}>{att.status_id ? t('compliance.editStatus') : t('compliance.assess')}</Button>}
        </Group>
        {!att.status_id && <Text size="sm" c="dimmed">{t('compliance.notAssessed')}</Text>}
        {st && (
          <Stack gap={2}>
            <Group gap="xs"><StatusChip tone={st.fields.state === 'attuato' ? 'ok' : st.fields.state === 'non_attuato' ? 'critical' : st.fields.state === 'parzialmente_attuato' ? 'warn' : 'neutral'}>{stateLabel(st.fields.state as string)}</StatusChip>
              {!!st.fields.next_review_date && <Text size="xs" c="dimmed">{t('compliance.nextReview')}: <FieldValue entity="requirement_status" def={field('next_review_date')} value={st.fields.next_review_date} /></Text>}</Group>
            {!!st.fields.implementation_description && <Text size="sm">{String(st.fields.implementation_description)}</Text>}
            {!!st.fields.na_rationale && <Text size="sm" c="dimmed">{t('fields.requirement_status.na_rationale')}: {String(st.fields.na_rationale)}</Text>}
          </Stack>
        )}
      </Stack>
      <Stack gap={4}>
        <Group justify="space-between">
          <Title order={5}>{t('compliance.actionsTitle')}</Title>
          {actionMeta?.permissions.includes('create') && <Button size="xs" variant="default" onClick={() => setCreating(true)}>{t('compliance.createAction')}</Button>}
        </Group>
        {att.actions.length === 0 && <EmptyState icon={<IconInbox size={22} stroke={1.6} />} title={t('compliance.noActions')} />}
        {att.actions.map((a) => (
          <Group key={a.id} gap="xs">
            <Anchor component="button" type="button" size="sm" onClick={() => navigate(`/tasks/actions?open=${a.id}`)}><Text span c="dimmed" size="xs" mr={6}>{a.code}</Text>{a.name}</Anchor>
            <StateChip state={a.status} />
            {a.due_date && <Text size="xs" c="dimmed">{new Date(`${a.due_date}T00:00:00`).toLocaleDateString()}</Text>}
          </Group>
        ))}
      </Stack>
      {editing && (
        <EntityDrawer meta={statusMeta as EntityMeta} id={editing} initialFields={editing === 'new' ? { requirement: { id: requirement.id, name: requirement.name } } : undefined}
          onClose={() => { setEditing(null); void qc.invalidateQueries({ queryKey: ['attuazione'] }) }} />
      )}
      {creating && <CreateActionModal requirement={requirement} onClose={(created) => { setCreating(false); if (created) void qc.invalidateQueries({ queryKey: ['attuazione'] }) }} />}
    </Stack>
  )
}

function CreateActionModal({ requirement, onClose }: { requirement: Entity; onClose: (created: boolean) => void }) {
  const { t } = useTranslation()
  const [title, setTitle] = useState('')
  const [due, setDue] = useState<string | null>(null)
  const [months, setMonths] = useState<number | string>('')
  const [error, setError] = useState<string | null>(null)
  const isRule = requirement.fields.classification === 'rule'
  const create = useMutation({
    mutationFn: () => api<{ code: string }>(`/compliance/requirements/${requirement.id}/actions/`, { method: 'POST', body: { title, due_date: due, recurrence_months: months === '' ? null : months } }),
    onSuccess: (r) => { notifications.show({ color: 'green', message: t('compliance.actionCreated', { code: r.code }) }); onClose(true) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  return (
    <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened onClose={() => onClose(false)} title={t('compliance.createAction')} centered>
      <form onSubmit={(e) => { e.preventDefault(); create.mutate() }}>
        <Stack gap="sm">
          <TextInput label={t('compliance.actionTitle')} required value={title} onChange={(e) => setTitle(e.currentTarget.value)} data-autofocus />
          <DateField label={t('fields.action.due_date')} value={due} onChange={setDue} />
          {isRule && <NumberInput label={t('compliance.recurrence')} description={t('compliance.recurrenceHelp')} min={1} max={120} value={months} onChange={setMonths} />}
          {error && <Alert color="red" role="alert">{error}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => onClose(false)}>{t('common.cancel')}</Button>
            <Button type="submit" loading={create.isPending} disabled={!title.trim()}>{t('common.create')}</Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  )
}
