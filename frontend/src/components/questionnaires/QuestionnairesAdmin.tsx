import { Alert, Anchor, Badge, Button, FileInput, Group, Modal, Select, Stack, Table, Text, TextInput, Textarea, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconClipboardList, IconDownload, IconPlus, IconUpload } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { api, ApiError, type Entity, type Page } from '../../api'
import { useCatalogOptions } from '../../catalogs'
import { errorMessage } from '../../errors'
import { useMeta } from '../../meta'
import { EmptyState } from '../ui/EmptyState'
import { StatusChip } from '../ui/StatusChip'
import { StructureEditor } from './StructureEditor'

const TONE: Record<string, 'neutral' | 'ok' | 'warn'> = { draft: 'warn', published: 'ok', withdrawn: 'neutral' }

/** Editor dei template di questionario (Amministrazione): elenco, versioni, struttura con anteprima, import/export JSON. */
export function QuestionnairesAdmin() {
  const [params, setParams] = useSearchParams()
  const id = params.get('template')
  return id ? <TemplateView id={id} onBack={() => setParams((p) => { const n = new URLSearchParams(p); n.delete('template'); n.delete('version'); return n }, { replace: false })} /> : <TemplateList onOpen={(x) => setParams((p) => { const n = new URLSearchParams(p); n.set('template', x); return n })} />
}

function TemplateList({ onOpen }: { onOpen: (id: string) => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const meta = useMeta().data?.find((m) => m.key === 'questionnaire_template')
  const usages = useCatalogOptions('questionnaire_usages')
  const list = useQuery({ queryKey: ['qtemplates'], queryFn: () => api<Page<Entity>>('/questionnaires/templates/?page_size=100') })
  const [creating, setCreating] = useState(false)
  const [importing, setImporting] = useState(false)
  const usageLabel = (c: unknown) => usages.find((u) => u.value === c)?.label ?? String(c ?? '')
  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-start">
        <Stack gap={2}>
          <Title order={3}>{t('questionnaires.title')}</Title>
          <Text size="sm" c="dimmed" maw={720}>{t('questionnaires.help')}</Text>
        </Stack>
        <Group gap="sm">
          {meta?.permissions.includes('import') && <Button variant="default" leftSection={<IconUpload size={16} />} onClick={() => setImporting(true)}>{t('questionnaires.import')}</Button>}
          {meta?.permissions.includes('create') && <Button leftSection={<IconPlus size={16} />} onClick={() => setCreating(true)}>{t('questionnaires.newTemplate')}</Button>}
        </Group>
      </Group>
      {list.data && list.data.results.length === 0 && <EmptyState icon={<IconClipboardList size={22} stroke={1.6} />} title={t('questionnaires.emptyTitle')} text={t('questionnaires.emptyText')} />}
      {list.data && list.data.results.length > 0 && (
        <Table.ScrollContainer minWidth={560} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
          <Table highlightOnHover>
            <Table.Thead><Table.Tr><Table.Th>{t('questionnaires.code')}</Table.Th><Table.Th>{t('entity.name')}</Table.Th><Table.Th>{t('questionnaires.usage')}</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {list.data.results.map((r) => (
                <Table.Tr key={r.id}>
                  <Table.Td><Anchor component="button" type="button" underline="always" fw={600} onClick={() => onOpen(r.id)}>{String(r.fields.code)}</Anchor></Table.Td>
                  <Table.Td>{r.name}</Table.Td>
                  <Table.Td>{usageLabel(r.fields.usage)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      {creating && <NewTemplate usages={usages} onClose={(created) => { setCreating(false); if (created) { void qc.invalidateQueries({ queryKey: ['qtemplates'] }); onOpen(created) } }} />}
      {importing && <ImportTemplate onClose={(res) => { setImporting(false); if (res) { void qc.invalidateQueries({ queryKey: ['qtemplates'] }); onOpen(res) } }} />}
    </Stack>
  )
}

function NewTemplate({ usages, onClose }: { usages: { value: string; label: string }[]; onClose: (id?: string) => void }) {
  const { t } = useTranslation()
  const [code, setCode] = useState('')
  const [name, setName] = useState('')
  const [usage, setUsage] = useState<string | null>(null)
  const [description, setDescription] = useState('')
  const [error, setError] = useState<string | null>(null)
  const create = useMutation({
    mutationFn: () => api<Entity>('/questionnaires/templates/', { method: 'POST', body: { name, description, fields: { code, usage } } }),
    onSuccess: (r) => onClose(r.id),
    onError: (e) => setError(errorMessage(t, e)),
  })
  return (
    <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened onClose={() => onClose()} title={t('questionnaires.newTemplate')} centered>
      <form onSubmit={(e) => { e.preventDefault(); create.mutate() }}>
        <Stack gap="sm">
          <TextInput label={t('questionnaires.code')} description={t('questionnaires.codeHelp')} required value={code} onChange={(e) => setCode(e.currentTarget.value.toUpperCase())} maxLength={40} data-autofocus />
          <TextInput label={t('entity.name')} required value={name} onChange={(e) => setName(e.currentTarget.value)} />
          <Select label={t('questionnaires.usage')} required data={usages} value={usage} onChange={setUsage} />
          <Textarea label={t('entity.description')} autosize minRows={2} value={description} onChange={(e) => setDescription(e.currentTarget.value)} />
          {error && <Alert color="red" role="alert">{error}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => onClose()}>{t('common.cancel')}</Button>
            <Button type="submit" loading={create.isPending} disabled={!code || !name.trim() || !usage}>{t('common.create')}</Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  )
}

function ImportTemplate({ onClose }: { onClose: (templateId?: string) => void }) {
  const { t } = useTranslation()
  const [data, setData] = useState<unknown>(null)
  const [preview, setPreview] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const run = useMutation({
    mutationFn: (dry: boolean) => api<{ action: string; template?: string }>('/questionnaires/import/', { method: 'POST', body: { data, dry_run: dry } }),
    onSuccess: (r, dry) => { if (dry) { setPreview(r.action); setError(null) } else { notifications.show({ color: 'green', message: t('questionnaires.imported') }); onClose(r.template) } },
    onError: (e) => { setPreview(null); setError(errorMessage(t, e)) },
  })
  return (
    <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened onClose={() => onClose()} title={t('questionnaires.import')} centered>
      <Stack gap="sm">
        <Text size="sm" c="dimmed">{t('questionnaires.importHelp')}</Text>
        <FileInput label={t('questionnaires.importFile')} accept="application/json,.json" placeholder={t('entity.addFile')}
          onChange={async (f) => {
            setPreview(null); setError(null)
            if (!f) return setData(null)
            try { const parsed = JSON.parse(await f.text()); setData(parsed); run.mutate(true, { onSuccess: () => undefined }) } catch { setData(null); setError(t('questionnaires.importNotJson')) }
          }} />
        {preview && <Alert color="blue" role="status">{t(`questionnaires.importPreview.${preview}`)}</Alert>}
        {error && <Alert color="red" role="alert">{error}</Alert>}
        <Group justify="flex-end">
          <Button variant="default" onClick={() => onClose()}>{t('common.cancel')}</Button>
          <Button loading={run.isPending && run.variables === false} disabled={!preview} onClick={() => run.mutate(false)}>{t('questionnaires.import')}</Button>
        </Group>
      </Stack>
    </Modal>
  )
}

function TemplateView({ id, onBack }: { id: string; onBack: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const vid = params.get('version')
  const tmeta = useMeta().data?.find((m) => m.key === 'questionnaire_template')
  const vmeta = useMeta().data?.find((m) => m.key === 'questionnaire_version')
  const usages = useCatalogOptions('questionnaire_usages')
  const tpl = useQuery({ queryKey: ['qtemplate', id], queryFn: () => api<Entity>(`/questionnaires/templates/${id}/`) })
  const versions = useQuery({ queryKey: ['qversions', id], queryFn: () => api<Page<Entity>>(`/questionnaires/versions/?f.template=${id}&page_size=100&ordering=-incremental_id`) })
  const [withdraw, setWithdraw] = useState<Entity | null>(null)
  const [note, setNote] = useState('')
  const [error, setError] = useState<string | null>(null)
  const refresh = () => { void qc.invalidateQueries({ queryKey: ['qversions', id] }); void qc.invalidateQueries({ queryKey: ['qtemplates'] }) }
  const setVid = (v: string | null) => setParams((p) => { const n = new URLSearchParams(p); if (v) n.set('version', v); else n.delete('version'); return n })
  const act = useMutation({
    mutationFn: (v: { version: Entity; to: string; note?: string }) => api(`/questionnaires/versions/${v.version.id}/transition/`, { method: 'POST', body: { to: v.to, note: v.note ?? '' } }),
    onSuccess: () => { setWithdraw(null); setNote(''); setError(null); refresh(); notifications.show({ color: 'green', message: t('transition.done') }) },
    onError: (e) => { setError(errorMessage(t, e)); if (e instanceof ApiError && e.code === 'structure_invalid') setError(t('questionnaires.publishInvalid')) },
  })
  const create = useMutation({
    mutationFn: () => api<Entity>('/questionnaires/versions/', { method: 'POST', body: { fields: { template: id } } }),
    onSuccess: (r) => { refresh(); setVid(r.id) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const remove = useMutation({
    mutationFn: (v: Entity) => api(`/questionnaires/versions/${v.id}/`, { method: 'DELETE' }),
    onSuccess: () => { setVid(null); refresh() },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const exportJson = async () => {
    const data = await api(`/questionnaires/templates/${id}/export/`)
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
    const a = document.createElement('a')
    a.href = url; a.download = `${tpl.data?.fields.code ?? 'template'}.json`; a.click(); URL.revokeObjectURL(url)
  }
  const items = versions.data?.results ?? []
  const current = items.find((v) => v.id === vid)
  const hasDraft = items.some((v) => v.fields.status === 'draft')
  const canApprove = vmeta?.permissions.includes('approve')
  const canEdit = vmeta?.permissions.includes('edit')
  if (!tpl.data) return null
  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-start">
        <Stack gap={2}>
          <Anchor component="button" type="button" size="sm" onClick={onBack}>← {t('questionnaires.back')}</Anchor>
          <Title order={3}>{String(tpl.data.fields.code)} · {tpl.data.name}</Title>
          <Text size="sm" c="dimmed">{usages.find((u) => u.value === tpl.data?.fields.usage)?.label}</Text>
        </Stack>
        <Group gap="sm">
          {tmeta?.permissions.includes('export') && <Button variant="default" leftSection={<IconDownload size={16} />} onClick={() => void exportJson()}>{t('questionnaires.export')}</Button>}
          {vmeta?.permissions.includes('create') && !hasDraft && <Button leftSection={<IconPlus size={16} />} loading={create.isPending} onClick={() => create.mutate()}>{t('questionnaires.newVersion')}</Button>}
        </Group>
      </Group>
      {error && <Alert color="red" role="alert" withCloseButton closeButtonLabel={t('common.close')} onClose={() => setError(null)}>{error}</Alert>}
      <Table.ScrollContainer minWidth={520} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
        <Table>
          <Table.Thead><Table.Tr><Table.Th>{t('questionnaires.version')}</Table.Th><Table.Th>{t('questionnaires.status')}</Table.Th><Table.Th>{t('questionnaires.publishedOn')}</Table.Th><Table.Th>{t('questionnaires.actions')}</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {items.map((v) => {
              const st = String(v.fields.status)
              return (
                <Table.Tr key={v.id}>
                  <Table.Td><Anchor component="button" type="button" underline="always" fw={600} onClick={() => setVid(v.id === vid ? null : v.id)}>{t('questionnaires.versionN', { n: Number(v.fields.number) })}</Anchor></Table.Td>
                  <Table.Td><StatusChip tone={TONE[st] ?? 'neutral'} size="sm">{t(`states.questionnaire_version.${st}`, { defaultValue: st })}</StatusChip></Table.Td>
                  <Table.Td>{v.fields.published_at ? String(v.fields.published_at) : '—'}</Table.Td>
                  <Table.Td>
                    <Group gap="xs">
                      {st === 'draft' && canApprove && <Button size="compact-xs" loading={act.isPending && act.variables?.version.id === v.id} onClick={() => act.mutate({ version: v, to: 'published' })}>{t('questionnaires.publish')}</Button>}
                      {st === 'draft' && vmeta?.permissions.includes('delete') && <Button size="compact-xs" variant="default" color="red" onClick={() => remove.mutate(v)}>{t('entity.delete')}</Button>}
                      {st === 'published' && canApprove && <Button size="compact-xs" variant="default" onClick={() => { setWithdraw(v); setNote('') }}>{t('questionnaires.withdraw')}</Button>}
                    </Group>
                  </Table.Td>
                </Table.Tr>
              )
            })}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {current && (
        <Stack gap="xs">
          <Group gap="xs">
            <Title order={4}>{t('questionnaires.versionN', { n: Number(current.fields.number) })}</Title>
            <Badge variant="light" color="grace">{current.fields.status === 'draft' ? t('questionnaires.editing') : t('questionnaires.readOnly')}</Badge>
          </Group>
          <StructureEditor key={current.id} version={current} readOnly={current.fields.status !== 'draft' || !canEdit} />
        </Stack>
      )}
      {!current && items.length > 0 && <Text size="sm" c="dimmed">{t('questionnaires.pickVersion')}</Text>}
      <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened={!!withdraw} onClose={() => setWithdraw(null)} title={t('questionnaires.withdraw')} centered>
        <Textarea label={t('transition.noteRequired')} required autosize minRows={2} value={note} onChange={(e) => setNote(e.currentTarget.value)} data-autofocus />
        <Group justify="flex-end" mt="md">
          <Button variant="default" onClick={() => setWithdraw(null)}>{t('common.cancel')}</Button>
          <Button disabled={!note.trim()} loading={act.isPending} onClick={() => withdraw && act.mutate({ version: withdraw, to: 'withdrawn', note })}>{t('questionnaires.withdraw')}</Button>
        </Group>
      </Modal>
    </Stack>
  )
}
