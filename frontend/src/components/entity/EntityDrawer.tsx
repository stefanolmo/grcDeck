import { Alert, Button, Drawer, Group, Modal, MultiSelect, Stack, Tabs, Text, TextInput, Textarea, Timeline, Badge, Loader } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Entity, type EntityMeta, type Revision } from '../../api'
import { errorMessage } from '../../errors'
import { useLabel, useMeta } from '../../meta'
import { ConnectionSelect } from './ConnectionSelect'
import { FieldInput, toWriteValue } from './FieldInput'

interface Props {
  meta: EntityMeta
  id: string | 'new'
  onClose: () => void
}

type Dir = { id: string; email: string; full_name: string }

export function EntityDrawer({ meta, id, onClose }: Props) {
  const { t, i18n } = useTranslation()
  const label = useLabel()
  const qc = useQueryClient()
  const all = useMeta().data ?? []
  const isNew = id === 'new'
  const canEdit = meta.permissions.includes('edit') || (isNew && meta.permissions.includes('create'))
  const canDelete = !isNew && meta.permissions.includes('delete')

  const entity = useQuery({
    queryKey: ['entity', meta.key, id],
    enabled: !isNew,
    queryFn: () => api<Entity>(`${meta.path}/${id}/`),
  })
  const directory = useQuery({ queryKey: ['directory'], queryFn: () => api<Dir[]>('/directory/users'), staleTime: 60_000 })

  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [cf, setCf] = useState<Record<string, unknown>>({})
  const [conns, setConns] = useState<Record<string, string[]>>({})
  const [resp, setResp] = useState<string[]>([])
  const [error, setError] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)

  useEffect(() => {
    const e = entity.data
    if (isNew) {
      const defaults: Record<string, unknown> = {}
      for (const d of meta.custom_fields) if (d.default != null) defaults[d.name] = d.default
      setName(''); setDescription(''); setCf(defaults); setConns({}); setResp([])
    } else if (e) {
      setName(e.name); setDescription(e.description); setCf(e.custom_fields)
      setConns(e.connections); setResp(e.responsible_users.map((u) => u.id))
    }
    setError(null)
  }, [entity.data, isNew, meta])

  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: ['entities', meta.key] })
    void qc.invalidateQueries({ queryKey: ['entity', meta.key] })
    void qc.invalidateQueries({ queryKey: ['history', meta.key] })
    void qc.invalidateQueries({ queryKey: ['conn-search'] })
    void qc.invalidateQueries({ queryKey: ['conn-selected'] })
  }

  const save = useMutation({
    mutationFn: () => {
      const customFields: Record<string, unknown> = {}
      for (const d of meta.custom_fields) customFields[d.name] = toWriteValue(d, cf[d.name])
      const body: Record<string, unknown> = {
        name, description, custom_fields: customFields, connections: conns, responsible_users: resp,
      }
      if (isNew) return api<Entity>(`${meta.path}/`, { method: 'POST', body })
      return api<Entity>(`${meta.path}/${id}/`, { method: 'PATCH', body: { ...body, version: entity.data?.version } })
    },
    onSuccess: () => {
      invalidate()
      notifications.show({ color: 'green', message: t('entity.saved') })
      if (isNew) onClose()
    },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const remove = useMutation({
    mutationFn: () => api(`${meta.path}/${id}/`, { method: 'DELETE' }),
    onSuccess: () => { invalidate(); notifications.show({ color: 'green', message: t('entity.deleted') }); onClose() },
    onError: (e) => { setConfirmDelete(false); setError(errorMessage(t, e)) },
  })

  const title = isNew ? t('entity.new', { name: t(`entityOne.${meta.key}`) })
    : entity.data ? `#${entity.data.incremental_id} ${entity.data.name}` : '…'

  return (
    <Drawer closeButtonProps={{ 'aria-label': t('common.close') }} opened onClose={onClose} position="right" size="xl" title={title} padding="lg">
      {!isNew && entity.isLoading && <Loader />}
      {(isNew || entity.data) && (
        <Tabs defaultValue="details">
          <Tabs.List mb="md">
            <Tabs.Tab value="details">{t('entity.details')}</Tabs.Tab>
            {!isNew && <Tabs.Tab value="history">{t('entity.history')}</Tabs.Tab>}
          </Tabs.List>

          <Tabs.Panel value="details">
            <form onSubmit={(ev: FormEvent) => { ev.preventDefault(); save.mutate() }}>
              <Stack gap="sm">
                <TextInput label={t('entity.name')} required disabled={!canEdit} value={name}
                  onChange={(e) => setName(e.currentTarget.value)} maxLength={255} />
                <Textarea label={t('entity.description')} autosize minRows={2} disabled={!canEdit}
                  value={description} onChange={(e) => setDescription(e.currentTarget.value)} />
                <MultiSelect label={t('entity.responsible')} searchable clearable disabled={!canEdit}
                  data={(directory.data ?? []).map((u) => ({ value: u.id, label: u.full_name === u.email ? u.email : `${u.full_name} (${u.email})` }))}
                  value={resp} onChange={setResp} />

                {meta.custom_fields.map((d) => (
                  <FieldInput key={d.name} def={d} value={cf[d.name]} disabled={!canEdit}
                    onChange={(v) => setCf((p) => ({ ...p, [d.name]: v }))}
                    onError={(e) => setError(errorMessage(t, e))} />
                ))}

                {meta.connections.length > 0 && <Text fw={600} mt="sm">{t('entity.connections')}</Text>}
                {meta.connections.map((c) => (
                  <ConnectionSelect key={c.key} conn={c} target={all.find((m) => m.key === c.target)}
                    value={conns[c.key] ?? []} disabled={!canEdit} excludeId={isNew ? undefined : id}
                    onChange={(v) => setConns((p) => ({ ...p, [c.key]: v }))} />
                ))}

                {error && <Alert color="red" role="alert">{error}</Alert>}
                <Group justify="space-between" mt="sm">
                  <div>
                    {canDelete && <Button color="red" variant="subtle" onClick={() => setConfirmDelete(true)}>{t('entity.delete')}</Button>}
                  </div>
                  <Group>
                    <Button variant="default" onClick={onClose}>{t('common.cancel')}</Button>
                    {canEdit && <Button type="submit" loading={save.isPending}>{t('common.save')}</Button>}
                  </Group>
                </Group>
              </Stack>
            </form>
          </Tabs.Panel>

          {!isNew && (
            <Tabs.Panel value="history">
              <History meta={meta} id={id} lang={i18n.resolvedLanguage ?? 'it'} label={label} />
            </Tabs.Panel>
          )}
        </Tabs>
      )}

      <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened={confirmDelete} onClose={() => setConfirmDelete(false)} title={t('entity.delete')} centered>
        <Text size="sm" mb="md">{t('entity.deleteConfirm')}</Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={() => setConfirmDelete(false)}>{t('common.cancel')}</Button>
          <Button color="red" loading={remove.isPending} onClick={() => remove.mutate()}>{t('entity.delete')}</Button>
        </Group>
      </Modal>
    </Drawer>
  )
}

function History({ meta, id, lang, label }: { meta: EntityMeta; id: string; lang: string; label: ReturnType<typeof useLabel> }) {
  const { t } = useTranslation()
  const hist = useQuery({ queryKey: ['history', meta.key, id], queryFn: () => api<Revision[]>(`${meta.path}/${id}/history/`) })
  const describe = (c: string) => {
    if (c.startsWith('custom_fields.')) {
      const d = meta.custom_fields.find((f) => f.name === c.slice(14))
      return d ? label(d.labels, d.name) : c.slice(14)
    }
    if (c.startsWith('connections.')) {
      const k = c.slice(12)
      const conn = meta.connections.find((x) => x.key === k)
      return conn ? label(conn.labels, k) : k
    }
    return t(`entity.field.${c}`, { defaultValue: c })
  }
  if (hist.isLoading) return <Loader />
  return (
    <Timeline active={0} bulletSize={14} lineWidth={2}>
      {hist.data?.map((r) => (
        <Timeline.Item key={r.version} title={<Group gap="xs"><Badge size="sm">v{r.version}</Badge><Text size="sm">{t(`entity.action.${r.action}`)}</Text></Group>}>
          <Text size="xs" c="dimmed">{r.user || '—'} · {new Date(r.created_at).toLocaleString(lang)}</Text>
          {r.action === 'update' && <Text size="xs" mt={2}>{r.changes.map(describe).join(', ')}</Text>}
        </Timeline.Item>
      ))}
    </Timeline>
  )
}
