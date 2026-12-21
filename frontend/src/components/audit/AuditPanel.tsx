import { Alert, Anchor, Button, FileInput, Group, Modal, Paper, Progress, Select, Stack, Table, Text, TextInput, Textarea, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconDownload, IconListCheck } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, uploadFile, type Entity, type EntityMeta, type FileInfo, type Page } from '../../api'
import { errorMessage } from '../../errors'
import { useMeta } from '../../meta'
import { EntityDrawer } from '../entity/EntityDrawer'
import { EmptyState } from '../ui/EmptyState'
import { StatusChip, type Tone } from '../ui/StatusChip'

const RESULTS = ['not_verified', 'compliant', 'non_compliant', 'observation'] as const
const RESULT_TONE: Record<string, Tone> = { not_verified: 'neutral', compliant: 'ok', non_compliant: 'critical', observation: 'warn' }
const FINDING_TONE: Record<string, Tone> = { major: 'critical', minor: 'high', observation: 'warn', improvement: 'info' }

interface Overview {
  checklist: Record<string, number>; checklist_total: number
  findings: { total: number; by_type: Record<string, number>; by_state: Record<string, number> }
  requests: { total: number; open: number }; scope: Record<string, number>
}

/** Scheda audit: avanzamento, checklist (generazione e compilazione), rilievi e richieste dell'ispettore, export del rapporto. */
export function AuditPanel({ meta, entity }: { meta: EntityMeta; entity: Entity }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const metas = useMeta().data ?? []
  const imeta = metas.find((m) => m.key === 'audit_checklist_item')
  const fmeta = metas.find((m) => m.key === 'finding')
  const rmeta = metas.find((m) => m.key === 'inspection_request')
  const status = String(entity.fields.status)
  const external = entity.fields.audit_type === 'external'
  const checklistOpen = status === 'planned' || status === 'in_progress'
  const ov = useQuery({ queryKey: ['audit-overview', entity.id], queryFn: () => api<Overview>(`/audit/audits/${entity.id}/overview/`) })
  const items = useQuery({ queryKey: ['audit-checklist', entity.id], queryFn: () => api<Page<Entity>>(`/audit/checklist/?f.audit=${entity.id}&ordering=incremental_id&page_size=200`) })
  const findings = useQuery({ queryKey: ['audit-findings', entity.id], enabled: !!fmeta, retry: false, queryFn: () => api<Page<Entity>>(`/audit/findings/?f.audit=${entity.id}&page_size=100`) })
  const requests = useQuery({ queryKey: ['audit-requests', entity.id], enabled: external && !!rmeta, retry: false, queryFn: () => api<Page<Entity>>(`/audit/requests/?f.audit=${entity.id}&page_size=100`) })
  const [gen, setGen] = useState(false)
  const [detail, setDetail] = useState<Entity | null>(null)
  const [newFinding, setNewFinding] = useState(false)
  const [newRequest, setNewRequest] = useState(false)
  const [reqOpen, setReqOpen] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const refresh = () => { for (const k of ['audit-overview', 'audit-checklist', 'audit-findings', 'audit-requests']) void qc.invalidateQueries({ queryKey: [k, entity.id] }) }
  const setResult = useMutation({
    mutationFn: (v: { item: Entity; result: string }) => api(`/audit/checklist/${v.item.id}/`, { method: 'PATCH', body: { fields: { result: v.result }, version: v.item.version } }),
    onSuccess: refresh, onError: (e) => setError(errorMessage(t, e)),
  })
  const download = async () => {
    const res = await fetch(`/api/audit/audits/${entity.id}/export/`, { credentials: 'same-origin' })
    if (!res.ok) return setError(t('errors.permission_denied'))
    const url = URL.createObjectURL(await res.blob())
    const a = document.createElement('a')
    a.href = url; a.download = `${entity.fields.code}.xlsx`; a.click(); URL.revokeObjectURL(url)
  }
  const canWriteItems = !!imeta?.permissions.includes('edit') && checklistOpen
  const total = ov.data?.checklist_total ?? 0
  const verified = total - (ov.data?.checklist.not_verified ?? 0)
  return (
    <Stack gap="lg">
      {error && <Alert color="red" role="alert" withCloseButton closeButtonLabel={t('common.close')} onClose={() => setError(null)}>{error}</Alert>}
      <Group justify="space-between">
        <Group gap="xl">
          <Stack gap={0}><Text size="xs" c="dimmed">{t('audit.checklist')}</Text><Text fw={700}>{verified}/{total}</Text></Stack>
          <Stack gap={0}><Text size="xs" c="dimmed">{t('audit.findings')}</Text><Text fw={700}>{ov.data?.findings.total ?? 0}</Text></Stack>
          {external && <Stack gap={0}><Text size="xs" c="dimmed">{t('audit.openRequests')}</Text><Text fw={700}>{ov.data?.requests.open ?? 0}</Text></Stack>}
        </Group>
        {meta.permissions.includes('export') && <Button variant="default" size="xs" leftSection={<IconDownload size={14} />} onClick={() => void download()}>{t('audit.exportReport')}</Button>}
      </Group>
      <Paper withBorder p="md" radius="md">
        <Stack gap="xs">
          <Group justify="space-between">
            <Title order={5}>{t('audit.checklist')}</Title>
            {canWriteItems && meta.permissions.includes('edit') && <Button size="xs" variant="light" onClick={() => setGen(true)}>{t('audit.generate')}</Button>}
          </Group>
          {total > 0 && <Progress value={total ? (verified / total) * 100 : 0} aria-label={t('audit.checklistProgress')} size="sm" />}
          {!checklistOpen && total > 0 && <Text size="xs" c="dimmed">{t('audit.checklistLocked')}</Text>}
          {items.data && total === 0 && <EmptyState icon={<IconListCheck size={22} stroke={1.6} />} title={t('audit.checklistEmptyTitle')} text={t('audit.checklistEmptyText')} />}
          {(items.data?.results.length ?? 0) > 0 && (
            <Table.ScrollContainer minWidth={640} mah={420} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
              <Table verticalSpacing="xs">
                <Table.Thead><Table.Tr><Table.Th>{t('audit.item')}</Table.Th><Table.Th w={190}>{t('audit.result')}</Table.Th><Table.Th w={90}>{t('audit.evidence')}</Table.Th><Table.Th w={110} /></Table.Tr></Table.Thead>
                <Table.Tbody>
                  {items.data!.results.map((i) => (
                    <Table.Tr key={i.id}>
                      <Table.Td><Text size="sm" lineClamp={2}>{String(i.fields.question)}</Text></Table.Td>
                      <Table.Td>
                        {canWriteItems ? (
                          <Select aria-label={t('audit.result')} size="xs" allowDeselect={false} value={String(i.fields.result)} data={RESULTS.map((r) => ({ value: r, label: t(`audit.results.${r}`) }))}
                            onChange={(v) => v && setResult.mutate({ item: i, result: v })} />
                        ) : <StatusChip tone={RESULT_TONE[String(i.fields.result)] ?? 'neutral'} size="sm">{t(`audit.results.${String(i.fields.result)}`)}</StatusChip>}
                      </Table.Td>
                      <Table.Td>{(i.fields.evidence as FileInfo[] | undefined)?.length ?? 0}</Table.Td>
                      <Table.Td><Button size="compact-xs" variant="subtle" onClick={() => setDetail(i)}>{canWriteItems ? t('audit.notesEvidence') : t('audit.view')}</Button></Table.Td>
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
          <Group justify="space-between">
            <Title order={5}>{t('audit.findings')}</Title>
            {fmeta?.permissions.includes('create') && status !== 'closed' && <Button size="xs" variant="light" onClick={() => setNewFinding(true)}>{t('audit.newFinding')}</Button>}
          </Group>
          {findings.data && findings.data.results.length === 0 && <Text size="sm" c="dimmed">{t('audit.noFindings')}</Text>}
          {findings.data?.results.map((f) => (
            <Group key={f.id} gap="sm" wrap="nowrap">
              <StatusChip tone={FINDING_TONE[String(f.fields.finding_type)] ?? 'neutral'} size="sm">{t(`fieldOptions.finding.finding_type.${String(f.fields.finding_type)}`)}</StatusChip>
              <Anchor component={Link} to={`/audit/findings?open=${f.id}`} size="sm" underline="always">{f.code} {f.name}</Anchor>
              <Text size="xs" c="dimmed">{t(`states.finding.${String(f.fields.status)}`)}</Text>
            </Group>
          ))}
          {entity.fields.no_findings ? <Text size="sm">{t('audit.noFindingsDeclared')}: {String(entity.fields.no_findings_reason ?? '')}</Text> : null}
        </Stack>
      </Paper>
      {external && (
        <Paper withBorder p="md" radius="md">
          <Stack gap="xs">
            <Group justify="space-between">
              <Title order={5}>{t('audit.requests')}</Title>
              {rmeta?.permissions.includes('create') && status !== 'closed' && <Button size="xs" variant="light" onClick={() => setNewRequest(true)}>{t('audit.newRequest')}</Button>}
            </Group>
            <Text size="xs" c="dimmed">{t('audit.requestsHelp')}</Text>
            {requests.data && requests.data.results.length === 0 && <Text size="sm" c="dimmed">{t('audit.noRequests')}</Text>}
            {requests.data?.results.map((r) => (
              <Group key={r.id} gap="sm" wrap="nowrap">
                <StatusChip tone={r.fields.status === 'fulfilled' ? 'ok' : 'warn'} size="sm">{t(`states.inspection_request.${String(r.fields.status)}`)}</StatusChip>
                <Anchor component="button" type="button" size="sm" underline="always" ta="left" onClick={() => setReqOpen(r.id)}>{r.name}</Anchor>
                <Text size="xs" c="dimmed">{r.fields.due_date ? String(r.fields.due_date) : ''}</Text>
              </Group>
            ))}
          </Stack>
        </Paper>
      )}
      {gen && <GenerateModal auditId={entity.id} onClose={(done) => { setGen(false); if (done) refresh() }} />}
      {detail && <ItemModal item={detail} editable={canWriteItems} onClose={(done) => { setDetail(null); if (done) refresh() }} />}
      {newFinding && fmeta && <EntityDrawer meta={fmeta} id="new" initialFields={{ audit: { id: entity.id, name: entity.name } }} onClose={() => { setNewFinding(false); refresh() }} />}
      {(newRequest || reqOpen) && rmeta && <EntityDrawer meta={rmeta} id={reqOpen ?? 'new'} initialFields={{ audit: { id: entity.id, name: entity.name } }} onClose={() => { setNewRequest(false); setReqOpen(null); refresh() }} />}
    </Stack>
  )
}

function GenerateModal({ auditId, onClose }: { auditId: string; onClose: (done: boolean) => void }) {
  const { t } = useTranslation()
  const [source, setSource] = useState<string>('requirements')
  const [framework, setFramework] = useState<string | null>(null)
  const [fn, setFn] = useState<string | null>(null)
  const [category, setCategory] = useState('')
  const [template, setTemplate] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<{ created: number; skipped: number } | null>(null)
  const fws = useQuery({ queryKey: ['audit-fws'], queryFn: () => api<Page<Entity>>('/compliance/frameworks/?page_size=100') })
  const tpls = useQuery({ queryKey: ['audit-templates'], retry: false, queryFn: () => api<Page<Entity>>('/questionnaires/templates/?f.usage=audit&page_size=100') })
  const run = useMutation({
    mutationFn: () => api<{ created: number; skipped: number }>(`/audit/audits/${auditId}/generate-checklist/`, { method: 'POST', body: { source, framework, function: fn ?? '', category, template } }),
    onSuccess: (r) => { setResult(r); setError(null) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  return (
    <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened onClose={() => onClose(!!result)} centered size="lg" title={t('audit.generate')}>
      <Stack gap="sm">
        <Text size="sm" c="dimmed">{t('audit.generateHelp')}</Text>
        <Select label={t('audit.source')} allowDeselect={false} value={source} onChange={(v) => v && setSource(v)} data={[{ value: 'requirements', label: t('audit.sourceRequirements') }, { value: 'template', label: t('audit.sourceTemplate') }]} />
        {source === 'requirements' ? (
          <>
            <Select label={t('entities.framework')} description={t('audit.frameworkHelp')} clearable data={(fws.data?.results ?? []).map((f) => ({ value: f.id, label: f.name }))} value={framework} onChange={setFramework} />
            {framework && (
              <Group grow align="flex-start">
                <Select label={t('audit.function')} clearable value={fn} onChange={setFn} data={['GV', 'ID', 'PR', 'DE', 'RS', 'RC'].map((c) => ({ value: c, label: `${c} ${t(`compliance.functions.${c}`)}` }))} />
                <TextInput label={t('audit.category')} placeholder="PR.AA" value={category} onChange={(e) => setCategory(e.currentTarget.value)} />
              </Group>
            )}
          </>
        ) : (
          <Select label={t('audit.template')} data={(tpls.data?.results ?? []).map((x) => ({ value: String(x.fields.code), label: `${x.fields.code} · ${x.name}` }))} value={template} onChange={setTemplate} />
        )}
        {result && <Alert color="green" role="status">{t('audit.generated', result)}</Alert>}
        {error && <Alert color="red" role="alert">{error}</Alert>}
        <Group justify="flex-end">
          <Button variant="default" onClick={() => onClose(!!result)}>{result ? t('common.close') : t('common.cancel')}</Button>
          <Button loading={run.isPending} disabled={source === 'template' && !template} onClick={() => run.mutate()}>{t('audit.generate')}</Button>
        </Group>
      </Stack>
    </Modal>
  )
}

function ItemModal({ item, editable, onClose }: { item: Entity; editable: boolean; onClose: (done: boolean) => void }) {
  const { t } = useTranslation()
  const [notes, setNotes] = useState(String(item.fields.notes ?? ''))
  const [files, setFiles] = useState<FileInfo[]>((item.fields.evidence as FileInfo[]) ?? [])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const save = useMutation({
    mutationFn: () => api(`/audit/checklist/${item.id}/`, { method: 'PATCH', body: { fields: { notes, evidence: files.map((f) => f.id) }, version: item.version } }),
    onSuccess: () => { notifications.show({ color: 'green', message: t('entity.saved') }); onClose(true) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  return (
    <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened onClose={() => onClose(false)} centered size="lg" title={t('audit.notesEvidence')}>
      <Stack gap="sm">
        <Text size="sm">{String(item.fields.question)}</Text>
        <Textarea label={t('audit.notes')} autosize minRows={3} disabled={!editable} value={notes} onChange={(e) => setNotes(e.currentTarget.value)} />
        {editable && <FileInput label={t('audit.addEvidence')} placeholder={t('entity.addFile')} value={null} disabled={busy} clearable={false}
          onChange={async (f) => { if (!f) return; setBusy(true); try { const up = await uploadFile(f); setFiles((x) => [...x, up]); setError(null) } catch (e) { setError(errorMessage(t, e)) } finally { setBusy(false) } }} />}
        {files.map((f) => (
          <Group key={f.id} gap="xs">
            <Anchor size="sm" underline="always" href={`/api/files/${f.id}/download`}>{f.name}</Anchor>
            {editable && <Button size="compact-xs" variant="subtle" onClick={() => setFiles(files.filter((x) => x.id !== f.id))}>{t('entity.remove')}</Button>}
          </Group>
        ))}
        {error && <Alert color="red" role="alert">{error}</Alert>}
        <Group justify="flex-end">
          <Button variant="default" onClick={() => onClose(false)}>{t('common.close')}</Button>
          {editable && <Button loading={save.isPending} onClick={() => save.mutate()}>{t('common.save')}</Button>}
        </Group>
      </Stack>
    </Modal>
  )
}
