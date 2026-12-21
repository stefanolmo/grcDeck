import { Alert, Anchor, Button, Group, Paper, Progress, Stack, Text, TextInput, Title } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type Entity, type EntityMeta } from '../../api'
import { useCatalogOptions } from '../../catalogs'
import { errorMessage } from '../../errors'
import { DateField } from '../DateField'
import { Notice } from '../ui/Notice'

interface Overview {
  actions: { id: string; code: string; name: string; status: string; due_date: string | null }[]
  progress: { total: number; verified: number }; suggested_state: string | null; needs_remediation: boolean
}

/** Scheda rilievo: azioni di rimedio con avanzamento (si chiude solo con tutte le azioni verificate) e proposta sul requisito. */
export function FindingPanel({ meta, entity }: { meta: EntityMeta; entity: Entity }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const states = useCatalogOptions('requirement_status_weights')
  const q = useQuery({ queryKey: ['finding-overview', entity.id], queryFn: () => api<Overview>(`/audit/findings/${entity.id}/overview/`) })
  const [title, setTitle] = useState('')
  const [due, setDue] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ['finding-overview', entity.id] })
    void qc.invalidateQueries({ queryKey: ['entity', 'finding', entity.id] })
    void qc.invalidateQueries({ queryKey: ['transitions', 'finding'] })
    void qc.invalidateQueries({ queryKey: ['actions'] })
  }
  const add = useMutation({
    mutationFn: () => api(`/audit/findings/${entity.id}/actions/`, { method: 'POST', body: { title, due_date: due } }),
    onSuccess: () => { setTitle(''); setDue(null); setError(null); refresh() },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const d = q.data
  const closed = entity.fields.status === 'closed'
  const pct = d && d.progress.total ? (d.progress.verified / d.progress.total) * 100 : 0
  return (
    <Stack gap="lg">
      {error && <Alert color="red" role="alert" withCloseButton closeButtonLabel={t('common.close')} onClose={() => setError(null)}>{error}</Alert>}
      {d?.suggested_state && !closed && <Notice tone="warn" role="status"><Text size="sm">{t('audit.proposal', { state: states.find((o) => o.value === d.suggested_state)?.label ?? d.suggested_state })}</Text></Notice>}
      <Paper withBorder p="md" radius="md">
        <Stack gap="xs">
          <Title order={5}>{t('audit.remediation')}</Title>
          <Text size="xs" c="dimmed">{d?.needs_remediation ? t('audit.remediationHelpRequired') : t('audit.remediationHelpOptional')}</Text>
          {d && d.progress.total > 0 && (
            <>
              <Text size="sm">{t('audit.actionsVerified', { done: d.progress.verified, total: d.progress.total })}</Text>
              <Progress value={pct} aria-label={t('audit.remediation')} size="sm" />
            </>
          )}
          {d && d.actions.length === 0 && <Text size="sm" c="dimmed">{t('audit.noActions')}</Text>}
          {d?.actions.map((a) => (
            <Group key={a.id} gap="sm" wrap="nowrap">
              <Anchor component={Link} to={`/tasks/actions?open=${a.id}`} size="sm" underline="always">{a.code} {a.name}</Anchor>
              <Text size="xs" c="dimmed">{t(`states.action.${a.status}`, { defaultValue: a.status })}</Text>
            </Group>
          ))}
          {meta.permissions.includes('edit') && !closed && (
            <Group align="flex-end" gap="xs">
              <TextInput label={t('audit.newAction')} size="xs" w={320} maxLength={300} value={title} onChange={(e) => setTitle(e.currentTarget.value)} />
              <DateField label={t('fields.action.due_date')} description={t('audit.dueDefault')} value={due} onChange={setDue} />
              <Button size="xs" disabled={!title.trim()} loading={add.isPending} onClick={() => add.mutate()}>{t('audit.createAction')}</Button>
            </Group>
          )}
        </Stack>
      </Paper>
    </Stack>
  )
}
