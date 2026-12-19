import { Alert, Anchor, Button, FileInput, Group, Modal, Paper, Stack, Text, TextInput, Textarea } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconFileText, IconPlus } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, uploadFile, type Entity, type EntityMeta, type FileInfo, type Page } from '../../api'
import { useCatalog } from '../../catalogs'
import { errorMessage } from '../../errors'
import { useMeta } from '../../meta'
import { DateField } from '../DateField'
import { TransitionBar } from '../entity/TransitionBar'
import { EmptyState } from '../ui/EmptyState'
import { StatusChip } from '../ui/StatusChip'
import { Notice } from '../ui/Notice'
import { CompareView } from './CompareView'

const TONES: Record<string, 'neutral' | 'info' | 'warn' | 'ok'> = { draft: 'neutral', in_review: 'info', in_approval: 'warn', published: 'ok', superseded: 'neutral', withdrawn: 'neutral' }
const EDITABLE = ['draft', 'in_review']

/** Versioni di un documento: elenco, nuova versione, ciclo di approvazione, pubblicazione e confronto. */
export function VersionsPanel({ document, canEdit }: { document: Entity; canEdit: boolean }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const meta = useMeta().data?.find((m) => m.key === 'document_version')
  const types = useCatalog('document_types')
  const approverKind = types.data?.items.find((i) => i.code === document.fields.doc_type)?.data.approver as string | undefined
  const q = useQuery({
    queryKey: ['versions', document.id],
    enabled: !!meta,
    queryFn: () => api<Page<Entity>>(`${meta!.path}/?f.document=${document.id}&page_size=100&ordering=-incremental_id`),
  })
  const [editing, setEditing] = useState<Entity | 'new' | null>(null)
  const [publishing, setPublishing] = useState<Entity | null>(null)
  const [compare, setCompare] = useState(false)
  if (!meta) return null
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ['versions', document.id] })
    void qc.invalidateQueries({ queryKey: ['entity', 'document', document.id] })
    void qc.invalidateQueries({ queryKey: ['entities', 'document'] })
    void qc.invalidateQueries({ queryKey: ['distribution', document.id] })
  }
  const items = q.data?.results ?? []
  const withdrawn = document.fields.status === 'withdrawn'
  const canCreate = canEdit && meta.permissions.includes('create') && !withdrawn
  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Text size="sm" c="dimmed" maw={520}>{t('policies.versionsHelp')}</Text>
        <Group gap="xs">
          {items.length >= 2 && <Button variant="default" size="xs" onClick={() => setCompare(true)}>{t('policies.compare')}</Button>}
          {canCreate && <Button size="xs" leftSection={<IconPlus size={14} />} onClick={() => setEditing('new')}>{t('policies.newVersion')}</Button>}
        </Group>
      </Group>
      {withdrawn && <Notice tone="warn" role="status">{t('policies.withdrawnNotice')}</Notice>}
      {q.data && items.length === 0 && (
        <EmptyState icon={<IconFileText size={22} stroke={1.6} />} title={t('policies.versionsEmptyTitle')} text={t('policies.versionsEmptyText')} />
      )}
      {items.map((v) => {
        const f = v.fields
        const status = String(f.status)
        const file = (f.file as FileInfo[] | undefined)?.[0]
        const res = (f.resolution_file as FileInfo[] | undefined)?.[0]
        return (
          <Paper key={v.id} withBorder p="md" radius="md">
            <Stack gap="xs">
              <Group justify="space-between" wrap="nowrap">
                <Group gap="sm">
                  <Text fw={700}>{t('policies.versionLabel', { number: String(f.number) })}</Text>
                  <StatusChip tone={TONES[status] ?? 'neutral'} size="sm">{t(`states.document_version.${status}`, { defaultValue: status })}</StatusChip>
                  {(document.fields.current_version as { id: string } | null)?.id === v.id && <StatusChip tone="ok" size="sm">{t('policies.inForce')}</StatusChip>}
                </Group>
                {canEdit && EDITABLE.includes(status) && <Button size="xs" variant="subtle" onClick={() => setEditing(v)}>{t('common.edit')}</Button>}
              </Group>
              <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>{String(f.change_notes ?? '')}</Text>
              <Group gap="lg" wrap="wrap">
                {file ? <Anchor underline="always" size="sm" href={`/api/files/${file.id}/download`}>{file.name}</Anchor> : <Text size="sm" c="dimmed">{t('policies.noFile')}</Text>}
                {!!file && <Text size="xs" c="dimmed">{t('policies.extraction.label')}: {t(`policies.extraction.${String(f.extraction_status)}`, { defaultValue: String(f.extraction_status) })}</Text>}
                {!!f.approved_at && <Text size="xs" c="dimmed">{t('policies.approvedOn', { date: String(f.approved_at) })}</Text>}
              </Group>
              {!!f.resolution_reference && (
                <Text size="xs" c="dimmed">
                  {t('policies.resolution')}: {String(f.resolution_reference)} {res && <Anchor underline="always" size="xs" href={`/api/files/${res.id}/download`}>{res.name}</Anchor>}
                </Text>
              )}
              <TransitionBar meta={meta} id={v.id} onChanged={refresh}
                intercept={(to) => { if (to === 'published' && approverKind === 'organi') { setPublishing(v); return true } return false }} />
            </Stack>
          </Paper>
        )
      })}
      {editing && <VersionForm meta={meta} document={document} version={editing === 'new' ? null : editing} onClose={(saved) => { setEditing(null); if (saved) refresh() }} />}
      {publishing && <PublishModal version={publishing} onClose={(done) => { setPublishing(null); if (done) { refresh(); void qc.invalidateQueries({ queryKey: ['transitions'] }) } }} />}
      {compare && <CompareView documentId={document.id} versions={items.map((v) => String(v.fields.number))} onClose={() => setCompare(false)} />}
    </Stack>
  )
}

function VersionForm({ meta, document, version, onClose }: { meta: EntityMeta; document: Entity; version: Entity | null; onClose: (saved: boolean) => void }) {
  const { t } = useTranslation()
  const suggested = useQuery({ queryKey: ['next-number', document.id], enabled: !version, queryFn: () => api<{ number: string }>(`/policies/documents/${document.id}/next-number/`) })
  const [number, setNumber] = useState<string | null>(version ? String(version.fields.number) : null)
  const [notes, setNotes] = useState(version ? String(version.fields.change_notes ?? '') : '')
  const [file, setFile] = useState<FileInfo | null>(version ? ((version.fields.file as FileInfo[] | undefined)?.[0] ?? null) : null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const value = number ?? suggested.data?.number ?? ''
  const save = useMutation({
    mutationFn: () => {
      const fields = { number: value, change_notes: notes, file: file ? [file.id] : [] }
      return version
        ? api(`${meta.path}/${version.id}/`, { method: 'PATCH', body: { fields, version: version.version } })
        : api(`${meta.path}/`, { method: 'POST', body: { fields: { ...fields, document: document.id } } })
    },
    onSuccess: () => { notifications.show({ color: 'green', message: t('policies.versionSaved') }); onClose(true) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  return (
    <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened onClose={() => onClose(false)} centered size="lg"
      title={version ? t('policies.editVersion', { number: value }) : t('policies.newVersion')}>
      <form onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
        <Stack gap="sm">
          <TextInput label={t('policies.versionNumber')} description={t('policies.versionNumberHelp')} required maxLength={20} maw={200}
            value={value} onChange={(e) => setNumber(e.currentTarget.value)} />
          <FileInput label={t('policies.versionFile')} description={t('policies.versionFileHelp')} placeholder={t('entity.addFile')} value={null} disabled={busy} clearable={false}
            accept=".docx,.pdf,.doc,.xlsx,.pptx,.odt"
            onChange={async (f) => { if (!f) return; setBusy(true); try { setFile(await uploadFile(f)); setError(null) } catch (e) { setError(errorMessage(t, e)) } finally { setBusy(false) } }} />
          {file && (
            <Group gap="xs">
              <Anchor underline="always" size="sm" href={`/api/files/${file.id}/download`}>{file.name}</Anchor>
              <Button size="compact-xs" variant="subtle" onClick={() => setFile(null)}>{t('entity.remove')}</Button>
            </Group>
          )}
          <Textarea label={t('policies.changeNotes')} description={t('policies.changeNotesHelp')} required autosize minRows={3} maxLength={5000}
            value={notes} onChange={(e) => setNotes(e.currentTarget.value)} />
          {error && <Alert color="red" role="alert">{error}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => onClose(false)}>{t('common.cancel')}</Button>
            <Button type="submit" loading={save.isPending} disabled={!value.trim() || !notes.trim()}>{t('common.save')}</Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  )
}

/** Delibera degli Organi: data, estremi e verbale, poi pubblicazione. */
function PublishModal({ version, onClose }: { version: Entity; onClose: (done: boolean) => void }) {
  const { t } = useTranslation()
  const [date, setDate] = useState<string | null>(null)
  const [ref, setRef] = useState('')
  const [file, setFile] = useState<FileInfo | null>(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const save = useMutation({
    mutationFn: () => api(`/policies/versions/${version.id}/publish/`, { method: 'POST', body: { approval_date: date, resolution_reference: ref, resolution_file: file ? [file.id] : [], note } }),
    onSuccess: () => { notifications.show({ color: 'green', message: t('policies.published') }); onClose(true) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  return (
    <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened onClose={() => onClose(false)} centered size="lg"
      title={t('policies.publishTitle', { number: String(version.fields.number) })}>
      <form onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
        <Stack gap="sm">
          <Text size="sm" c="dimmed">{t('policies.publishHelp')}</Text>
          <DateField label={t('policies.approvalDate')} required value={date} onChange={setDate} />
          <TextInput label={t('policies.resolutionReference')} required maxLength={300} value={ref} onChange={(e) => setRef(e.currentTarget.value)} />
          <FileInput label={t('policies.resolutionFile')} required placeholder={t('entity.addFile')} value={null} disabled={busy} clearable={false}
            onChange={async (f) => { if (!f) return; setBusy(true); try { setFile(await uploadFile(f)); setError(null) } catch (e) { setError(errorMessage(t, e)) } finally { setBusy(false) } }} />
          {file && <Anchor underline="always" size="sm" href={`/api/files/${file.id}/download`}>{file.name}</Anchor>}
          <Textarea label={t('transition.note')} autosize minRows={2} value={note} onChange={(e) => setNote(e.currentTarget.value)} />
          {error && <Alert color="red" role="alert">{error}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => onClose(false)}>{t('common.cancel')}</Button>
            <Button type="submit" loading={save.isPending} disabled={!date || !ref.trim() || !file}>{t('policies.publish')}</Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  )
}
