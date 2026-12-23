import { Alert, Anchor, Button, FileInput, Group, Modal, Paper, Stack, Table, Text, TextInput, Textarea, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, uploadFile, type Entity, type EntityMeta, type FileInfo, type Page } from '../../api'
import { errorMessage } from '../../errors'
import { useLabel, useMeta } from '../../meta'
import { DateField } from '../DateField'
import { DateTimeField } from '../DateTimeField'
import { EmptyState } from '../ui/EmptyState'
import { Notice } from '../ui/Notice'
import { StatusChip } from '../ui/StatusChip'
import { ActivityImpacts } from './ActivityImpacts'
import { CountdownChip, countdownTone, useNow, type NRow } from './common'

interface Overview {
  notifications: NRow[]
  proposals: { psnc: boolean; ict_systems: { id: string; name: string }[] }
  groups: string[]; campaign: { id: string; name: string } | null
}

export function useIncidentOverview(id: string) {
  return useQuery({ queryKey: ['incident-overview', id], queryFn: () => api<Overview>(`/incidents/incidents/${id}/overview/`), refetchInterval: 60_000 })
}

/** Striscia sempre visibile in testa alla scheda: il passo da inviare più urgente con il suo countdown. */
export function IncidentCountdown({ incidentId }: { incidentId: string }) {
  const { t } = useTranslation()
  const label = useLabel()
  const q = useIncidentOverview(incidentId)
  const now = useNow()
  const pending = (q.data?.notifications ?? []).filter((n) => n.status === 'to_send')
  if (pending.length === 0) return null
  const urgent = [...pending].sort((a, b) => (a.due_at ? new Date(a.due_at).getTime() : Infinity) - (b.due_at ? new Date(b.due_at).getTime() : Infinity))[0]
  const { tone } = countdownTone(urgent, now)
  return (
    <Notice tone={tone === 'critical' ? 'critical' : tone === 'warn' ? 'warn' : 'info'} role="status">
      <Group justify="space-between" gap="sm">
        <Text size="sm" fw={600}>{t('incidents.nextStep')}: {label(urgent.label, urgent.step)}</Text>
        <CountdownChip row={urgent} />
      </Group>
      {pending.length > 1 && <Text size="xs">{t('incidents.pendingMore', { count: pending.length - 1 })}</Text>}
    </Notice>
  )
}

/** Tab «Notifiche»: passi dei regimi attivi, registrazione dell'invio, proposte e azioni dell'incidente. */
export function IncidentPanel({ meta, entity }: { meta: EntityMeta; entity: Entity }) {
  const { t, i18n } = useTranslation()
  const label = useLabel()
  const qc = useQueryClient()
  const lang = i18n.resolvedLanguage
  const nmeta = useMeta().data?.find((m) => m.key === 'incident_notification')
  const q = useIncidentOverview(entity.id)
  const [reg, setReg] = useState<{ row: NRow; to: 'sent' | 'not_due' | 'to_send' } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const breach = useQuery({ queryKey: ['incident-breach', entity.id], enabled: !!entity.fields.personal_data_breach, retry: false, queryFn: () => api<Page<Entity>>(`/privacy/breaches/?f.incident=${entity.id}&page_size=1`) })
  const actions = useQuery({ queryKey: ['incident-actions', entity.id], retry: false, queryFn: () => api<Page<Entity>>(`/tasks/actions/?f.origin_type=incident&f.origin_id=${entity.id}&page_size=50`) })
  const [title, setTitle] = useState('')
  const [due, setDue] = useState<string | null>(null)
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ['incident-overview', entity.id] })
    void qc.invalidateQueries({ queryKey: ['incident-deadlines'] })
    void qc.invalidateQueries({ queryKey: ['entity', 'incident', entity.id] })
    void qc.invalidateQueries({ queryKey: ['transitions', 'incident'] })
  }
  const addAction = useMutation({
    mutationFn: () => api(`/incidents/incidents/${entity.id}/actions/`, { method: 'POST', body: { title, due_date: due } }),
    onSuccess: () => { setTitle(''); setDue(null); setError(null); void qc.invalidateQueries({ queryKey: ['incident-actions', entity.id] }); void qc.invalidateQueries({ queryKey: ['actions'] }) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const canWrite = !!nmeta?.permissions.includes('transition') && entity.fields.status !== 'closed'
  const canReopen = !!nmeta?.permissions.includes('approve') && entity.fields.status !== 'closed'
  const f = entity.fields
  const d = q.data
  return (
    <Stack gap="lg">
      {error && <Alert color="red" role="alert" withCloseButton closeButtonLabel={t('common.close')} onClose={() => setError(null)}>{error}</Alert>}
      {f.glpi_url ? <Anchor size="sm" underline="always" href={String(f.glpi_url)} target="_blank" rel="noopener noreferrer">{t('incidents.openInGlpi', { id: String(f.glpi_id) })}</Anchor> : null}
      {breach.data?.results[0] && (
        <Notice tone="info" role="status"><Text size="sm">{t('incidents.breachLinked')} <Anchor component={Link} to={`/privacy/breaches?open=${breach.data.results[0].id}`} underline="always" c="inherit">{breach.data.results[0].code}</Anchor></Text></Notice>
      )}
      {d?.proposals.psnc && (
        <Notice tone="warn" role="status">
          <Text size="sm" fw={600}>{t('incidents.proposePsnc')}</Text>
          <Text size="sm">{t('incidents.proposePsncText', { systems: d.proposals.ict_systems.map((s) => s.name).join(', ') })}</Text>
        </Notice>
      )}
      <ActivityImpacts meta={meta} entity={entity} />
      <Paper withBorder p="md" radius="md">
        <Stack gap="xs">
          <Title order={5}>{t('incidents.steps')}</Title>
          <Text size="xs" c="dimmed">{t('incidents.stepsHelp')}</Text>
          {d && d.notifications.length === 0 && <EmptyState title={t('incidents.noRegime')} text={t('incidents.noRegimeText')} />}
          {d && d.notifications.length > 0 && (
            <Table.ScrollContainer minWidth={640} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
              <Table>
                <Table.Thead><Table.Tr><Table.Th>{t('incidents.step')}</Table.Th><Table.Th>{t('incidents.dueAt')}</Table.Th><Table.Th>{t('incidents.countdown')}</Table.Th><Table.Th>{t('incidents.actionCol')}</Table.Th></Table.Tr></Table.Thead>
                <Table.Tbody>
                  {d.notifications.map((n) => (
                    <Table.Tr key={n.id}>
                      <Table.Td>
                        <Text size="sm" fw={600}>{label(n.label, n.step)}</Text>
                        {n.status === 'sent' && <Text size="xs" c="dimmed">{n.protocol_reference ? t('incidents.protocol', { ref: n.protocol_reference }) : ''}</Text>}
                        {n.status === 'not_due' && <Text size="xs" c="dimmed">{n.not_due_reason}</Text>}
                      </Table.Td>
                      <Table.Td>{n.due_at ? new Date(n.due_at).toLocaleString(lang) : n.base === 'previous' ? t('incidents.afterPrevious') : t('incidents.onRequest')}</Table.Td>
                      <Table.Td><CountdownChip row={n} /></Table.Td>
                      <Table.Td>
                        <Group gap="xs">
                          {n.status === 'to_send' && canWrite && <Button size="compact-xs" onClick={() => setReg({ row: n, to: 'sent' })}>{t('incidents.registerSent')}</Button>}
                          {n.status === 'to_send' && canWrite && <Button size="compact-xs" variant="default" onClick={() => setReg({ row: n, to: 'not_due' })}>{t('incidents.markNotDue')}</Button>}
                          {n.status !== 'to_send' && canReopen && <Button size="compact-xs" variant="default" onClick={() => setReg({ row: n, to: 'to_send' })}>{t('incidents.reopenStep')}</Button>}
                        </Group>
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          )}
        </Stack>
      </Paper>
      <Stack gap={4}>
        <Title order={5}>{t('incidents.groups')}</Title>
        {d?.groups.length ? <Group gap="xs">{d.groups.map((g) => <StatusChip key={g} tone="info" size="sm">{g}</StatusChip>)}</Group> : <Text size="sm" c="dimmed">{t('incidents.noGroups')}</Text>}
        {d?.campaign && <Text size="xs" c="dimmed">{t('incidents.groupsFrom', { name: d.campaign.name })}</Text>}
      </Stack>
      <Paper withBorder p="md" radius="md">
        <Stack gap="xs">
          <Title order={5}>{t('incidents.actions')}</Title>
          {actions.data?.results.length ? actions.data.results.map((a) => (
            <Anchor key={a.id} component={Link} to={`/tasks/actions?open=${a.id}`} size="sm" underline="always">{a.code} {a.name}</Anchor>
          )) : <Text size="sm" c="dimmed">{t('incidents.noActions')}</Text>}
          {meta.permissions.includes('edit') && (
            <Group align="flex-end" gap="xs">
              <TextInput label={t('incidents.newAction')} size="xs" w={320} value={title} onChange={(e) => setTitle(e.currentTarget.value)} maxLength={300} />
              <DateField label={t('fields.action.due_date')} value={due} onChange={setDue} />
              <Button size="xs" disabled={!title.trim()} loading={addAction.isPending} onClick={() => addAction.mutate()}>{t('incidents.createAction')}</Button>
            </Group>
          )}
        </Stack>
      </Paper>
      {reg && <RegisterModal row={reg.row} to={reg.to} onClose={(done) => { setReg(null); if (done) refresh() }} />}
    </Stack>
  )
}

function RegisterModal({ row, to, onClose }: { row: NRow; to: 'sent' | 'not_due' | 'to_send'; onClose: (done: boolean) => void }) {
  const { t } = useTranslation()
  const label = useLabel()
  const [sentAt, setSentAt] = useState<string | null>(new Date().toISOString())
  const [protocol, setProtocol] = useState('')
  const [file, setFile] = useState<FileInfo | null>(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const save = useMutation({
    mutationFn: () => api(`/incidents/notifications/${row.id}/register/`, { method: 'POST', body: { to, note, sent_at: to === 'sent' ? sentAt : null, protocol_reference: protocol, attachment: file ? [file.id] : [] } }),
    onSuccess: () => { notifications.show({ color: 'green', message: t('transition.done') }); onClose(true) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const noteRequired = to !== 'sent'
  return (
    <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened onClose={() => onClose(false)} centered size="lg" title={`${t(`incidents.reg.${to}`)} — ${label(row.label, row.step)}`}>
      <form onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
        <Stack gap="sm">
          <Text size="sm" c="dimmed">{t(`incidents.reg.${to}Help`)}</Text>
          {to === 'sent' && (
            <>
              <DateTimeField label={t('incidents.sentAt')} required value={sentAt} onChange={setSentAt} />
              <TextInput label={t('incidents.protocolLabel')} maxLength={200} value={protocol} onChange={(e) => setProtocol(e.currentTarget.value)} />
              <FileInput label={t('incidents.receipt')} placeholder={t('entity.addFile')} value={null} disabled={busy} clearable={false}
                onChange={async (f) => { if (!f) return; setBusy(true); try { setFile(await uploadFile(f)); setError(null) } catch (e) { setError(errorMessage(t, e)) } finally { setBusy(false) } }} />
              {file && <Anchor size="sm" underline="always" href={`/api/files/${file.id}/download`}>{file.name}</Anchor>}
            </>
          )}
          <Textarea label={noteRequired ? t('transition.noteRequired') : t('transition.note')} required={noteRequired} autosize minRows={2} value={note} onChange={(e) => setNote(e.currentTarget.value)} />
          {error && <Alert color="red" role="alert">{error}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => onClose(false)}>{t('common.cancel')}</Button>
            <Button type="submit" loading={save.isPending} disabled={(to === 'sent' && !sentAt) || (noteRequired && !note.trim())}>{t('incidents.confirm')}</Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  )
}
