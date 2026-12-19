import { Alert, Anchor, Button, Group, Paper, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router-dom'
import { api, type Entity, type EntityMeta, type Page } from '../../api'
import { useAuth } from '../../auth'
import { DateField } from '../DateField'
import { errorMessage } from '../../errors'
import { EmptyState } from '../ui/EmptyState'
import { fmtDate, useOutcomeLabel } from './common'

interface PortalInfo {
  accesses: { id: string; email: string; created_at: string; expires_at: string; revoked_at: string | null; state: string }[]
  logs: { at: string; ip: string; user_agent: string; event: string; detail: string }[]
}
interface FormInfo { score: number | null; max_score: number | null; outcome: { code?: string; applied?: boolean }; status: string }

/** Scheda dell'assessment: compilazione, esito, accessi del portale (fornitore) e azioni generate. */
export function AssessmentPanel({ meta, entity }: { meta: EntityMeta; entity: Entity }) {
  const { t, i18n } = useTranslation()
  const { user } = useAuth()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const lang = i18n.resolvedLanguage
  const f = entity.fields
  const status = String(f.status)
  const response = (f.response as { id: string } | null)?.id ?? null
  const supplier = f.recipient_kind === 'supplier'
  const outcomeLabel = useOutcomeLabel()
  const canEdit = meta.permissions.includes('edit')
  const [error, setError] = useState<string | null>(null)
  const form = useQuery({
    queryKey: ['qform-brief', response], enabled: !!response, retry: false,
    queryFn: () => api<FormInfo>(`/questionnaires/responses/${response}/form/`),
  })
  const portal = useQuery({ queryKey: ['portal-info', entity.id], enabled: supplier && status !== 'planned', retry: false, queryFn: () => api<PortalInfo>(`/suppliers/assessments/${entity.id}/portal/`) })
  const actions = useQuery({ queryKey: ['assessment-actions', entity.id], retry: false, queryFn: () => api<Page<Entity>>(`/tasks/actions/?f.origin_type=assessment_instance&f.origin_id=${entity.id}&page_size=50`) })
  const refresh = () => { void qc.invalidateQueries({ queryKey: ['entity', 'assessment_instance', entity.id] }); void qc.invalidateQueries({ queryKey: ['portal-info', entity.id] }) }
  const claim = useMutation({
    mutationFn: () => api<{ response: string | null }>(`/suppliers/assessments/${entity.id}/claim/`, { method: 'POST' }),
    onSuccess: (r) => { refresh(); if (r.response) navigate(`/questionnaires/responses/${r.response}`) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const resend = useMutation({
    mutationFn: () => api(`/suppliers/assessments/${entity.id}/portal-resend/`, { method: 'POST' }),
    onSuccess: () => { refresh(); notifications.show({ color: 'green', message: t('suppliers.linkResent') }) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const [title, setTitle] = useState('')
  const [due, setDue] = useState<string | null>(null)
  const addAction = useMutation({
    mutationFn: () => api(`/suppliers/assessments/${entity.id}/actions/`, { method: 'POST', body: { title, due_date: due } }),
    onSuccess: () => { setTitle(''); setDue(null); setError(null); void qc.invalidateQueries({ queryKey: ['assessment-actions', entity.id] }); void qc.invalidateQueries({ queryKey: ['actions'] }) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const canClaim = !f.recipient_user && !!f.recipient_role && user?.role === f.recipient_role && !!response
  const canResend = supplier && canEdit && ['sent', 'in_progress', 'rejected'].includes(status)
  return (
    <Stack gap="lg">
      {error && <Alert color="red" role="alert" withCloseButton closeButtonLabel={t('common.close')} onClose={() => setError(null)}>{error}</Alert>}
      <Paper withBorder p="md" radius="md">
        <Stack gap="xs">
          <Title order={5}>{t('suppliers.compilation')}</Title>
          {status === 'planned' && <Text size="sm" c="dimmed">{t('suppliers.plannedHelp', { date: fmtDate(f.planned_date, lang) })}</Text>}
          {supplier ? (
            <Text size="sm">{t('suppliers.recipientSupplier', { name: (f.recipient_contact as { name?: string; email?: string })?.name || '—', email: (f.recipient_contact as { email?: string })?.email || '—' })}</Text>
          ) : f.recipient_role && !f.recipient_user ? (
            <Text size="sm">{t('suppliers.recipientRole', { role: String(f.recipient_role) })}</Text>
          ) : null}
          <Group gap="lg">
            {form.data && (form.data.max_score ?? 0) > 0 && <Text size="sm">{t('questionnaires.score')}: <b>{form.data.score}</b> / {form.data.max_score}</Text>}
            {(f.outcome as string) || form.data?.outcome?.code ? <Text size="sm">{t('questionnaires.outcome')}: <b>{outcomeLabel((f.outcome as string) || form.data?.outcome?.code)}</b></Text> : null}
          </Group>
          <Group gap="sm">
            {canClaim && <Button size="xs" loading={claim.isPending} onClick={() => claim.mutate()}>{t('suppliers.claim')}</Button>}
            {response && !supplier && !canClaim && <Button size="xs" variant="default" component={Link} to={`/questionnaires/responses/${response}`}>{t('suppliers.openCompilation')}</Button>}
            {response && supplier && <Button size="xs" variant="default" component={Link} to={`/questionnaires/responses/${response}`}>{t('suppliers.viewAnswers')}</Button>}
          </Group>
        </Stack>
      </Paper>
      {supplier && status !== 'planned' && (
        <Paper withBorder p="md" radius="md">
          <Stack gap="xs">
            <Group justify="space-between">
              <Title order={5}>{t('suppliers.portal')}</Title>
              {canResend && <Button size="xs" variant="light" loading={resend.isPending} onClick={() => resend.mutate()}>{t('suppliers.resendLink')}</Button>}
            </Group>
            {portal.data?.accesses.map((a) => (
              <Text key={a.id} size="sm">{a.email} · {t('suppliers.linkCreated', { date: fmtDate(a.created_at, lang) })} · {t('suppliers.linkExpires', { date: fmtDate(a.expires_at, lang) })} · {t(`suppliers.linkState.${a.state}`, { defaultValue: a.state })}</Text>
            ))}
            {portal.data && portal.data.logs.length > 0 ? (
              <Table.ScrollContainer minWidth={520} mah={260} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
                <Table fz="xs">
                  <Table.Thead><Table.Tr><Table.Th>{t('suppliers.log.at')}</Table.Th><Table.Th>{t('suppliers.log.event')}</Table.Th><Table.Th>IP</Table.Th><Table.Th>{t('suppliers.log.agent')}</Table.Th></Table.Tr></Table.Thead>
                  <Table.Tbody>
                    {portal.data.logs.map((l, i) => (
                      <Table.Tr key={i}>
                        <Table.Td>{new Date(l.at).toLocaleString(lang)}</Table.Td>
                        <Table.Td>{t(`suppliers.log.events.${l.event}`, { defaultValue: l.event })}{l.detail ? ` (${l.detail})` : ''}</Table.Td>
                        <Table.Td>{l.ip || '—'}</Table.Td>
                        <Table.Td>{l.user_agent.slice(0, 60) || '—'}</Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </Table.ScrollContainer>
            ) : <Text size="sm" c="dimmed">{t('suppliers.log.empty')}</Text>}
          </Stack>
        </Paper>
      )}
      <Paper withBorder p="md" radius="md">
        <Stack gap="xs">
          <Title order={5}>{t('suppliers.actions')}</Title>
          {actions.data?.results.length ? actions.data.results.map((a) => (
            <Anchor key={a.id} component={Link} to={`/tasks/actions?open=${a.id}`} size="sm" underline="always">{a.code} {a.name}</Anchor>
          )) : <EmptyState title={t('suppliers.noActions')} text={t('suppliers.noActionsText')} />}
          {canEdit && !['cancelled'].includes(status) && (
            <Group align="flex-end" gap="xs">
              <TextInput label={t('suppliers.newAction')} size="xs" w={320} value={title} onChange={(e) => setTitle(e.currentTarget.value)} maxLength={300} />
              <DateField label={t('fields.action.due_date')} value={due} onChange={setDue} />
              <Button size="xs" disabled={!title.trim()} loading={addAction.isPending} onClick={() => addAction.mutate()}>{t('suppliers.createAction')}</Button>
            </Group>
          )}
        </Stack>
      </Paper>
    </Stack>
  )
}
