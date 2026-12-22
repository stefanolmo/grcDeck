import { Badge, Button, Group, Modal, Select, Stack, Table, Tabs, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconDownload, IconLock, IconUpload } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate, useParams } from 'react-router-dom'
import { api, type Labels } from '../api'
import { StatusChip } from '../components/ui/StatusChip'
import { EmptyState } from '../components/ui/EmptyState'
import { Notice } from '../components/ui/Notice'
import { StateDiagram } from '../components/workflows/StateDiagram'
import { TransitionEditor } from '../components/workflows/TransitionEditor'
import type { MachineDetail, MachineSummary, TransitionInfo } from '../components/workflows/types'
import { errorMessage } from '../errors'

interface HistoryRow { action: string; version: number; user: string; created_at: string; changes: string[]; snapshot: Record<string, unknown> }

export function WorkflowBuilder() {
  const { t, i18n } = useTranslation()
  const { entity } = useParams()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const lang = i18n.resolvedLanguage === 'en' ? 'en' : 'it'
  const list = useQuery({ queryKey: ['workflow-machines'], queryFn: () => api<{ results: MachineSummary[] }>('/workflows/machines/') })
  const detail = useQuery({ queryKey: ['workflow-machine', entity], queryFn: () => api<MachineDetail>(`/workflows/machines/${entity}/`), enabled: !!entity })
  const [editing, setEditing] = useState<TransitionInfo | null>(null)
  const [importData, setImportData] = useState<unknown>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  const entityName = (k: string) => t(`entities.${k}`, { defaultValue: k })
  const refreshAll = (d?: MachineDetail) => {
    if (d) qc.setQueryData(['workflow-machine', d.entity], d)
    void qc.invalidateQueries({ queryKey: ['workflow-machines'] })
    void qc.invalidateQueries({ queryKey: ['workflow-labels'] })
    void qc.invalidateQueries({ queryKey: ['transitions'] })
    void qc.invalidateQueries({ queryKey: ['workflow-history'] })
  }

  const byModule: Record<string, MachineSummary[]> = {}
  for (const m of list.data?.results ?? []) (byModule[m.module] ??= []).push(m)
  const groups = Object.entries(byModule).map(([module, items]) => ({
    group: t(`modules.${module}`, { defaultValue: module }),
    items: items.map((m) => ({ value: m.entity, label: `${entityName(m.entity)}${m.customized ? ` · ${t('workflows.customizedN', { count: m.customized })}` : ''}` })),
  }))

  const doExport = async () => {
    const data = await api('/workflows/export/')
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
    const a = document.createElement('a')
    a.href = url; a.download = 'grace-workflow.json'; a.click()
    URL.revokeObjectURL(url)
  }
  const doImport = useMutation({
    mutationFn: () => api<{ transitions: number; labels: number }>('/workflows/import/', { method: 'POST', body: importData }),
    onSuccess: (r) => { setImportData(null); refreshAll(); void qc.invalidateQueries({ queryKey: ['workflow-machine'] }); notifications.show({ color: 'green', message: t('workflows.imported', r) }) },
    onError: (e) => { setImportData(null); notifications.show({ color: 'red', message: errorMessage(t, e) }) },
  })

  return (
    <Stack>
      <Title order={2}>{t('modules.workflows')}</Title>
      <Text size="sm" c="dimmed">{t('workflows.intro')}</Text>
      <Notice tone="info" role="status"><Text size="sm">{t('workflows.limits')}</Text></Notice>
      <Group align="flex-end" justify="space-between">
        <Select label={t('workflows.entity')} placeholder={t('workflows.pick')} searchable w={360} data={groups} value={entity ?? null}
          onChange={(v) => navigate(v ? `/workflows/${v}` : '/workflows')} />
        <Group>
          <Button variant="default" leftSection={<IconDownload size={16} />} onClick={() => void doExport()}>{t('workflows.export')}</Button>
          <Button variant="default" leftSection={<IconUpload size={16} />} onClick={() => fileRef.current?.click()}>{t('workflows.import')}</Button>
          <input ref={fileRef} type="file" accept="application/json,.json" hidden aria-label={t('workflows.import')}
            onChange={(e) => {
              const f = e.currentTarget.files?.[0]; e.currentTarget.value = ''
              if (!f) return
              void f.text().then((txt) => { try { setImportData(JSON.parse(txt)) } catch { notifications.show({ color: 'red', message: t('errors.workflow_import_invalid') }) } })
            }} />
        </Group>
      </Group>

      {!entity && <EmptyState title={t('workflows.emptyTitle')} text={t('workflows.emptyText')} />}
      {entity && detail.data && <Machine detail={detail.data} lang={lang} onEdit={setEditing} onChanged={refreshAll} />}

      {detail.data && (
        <TransitionEditor key={editing?.key ?? 'none'} detail={detail.data} tr={editing} stateLabel={(s) => t(`states.${detail.data!.entity}.${s}`, { defaultValue: s })}
          onClose={() => setEditing(null)} onSaved={(d) => { refreshAll(d); setEditing(null); notifications.show({ color: 'green', message: t('entity.saved') }) }} />
      )}
      <Modal opened={!!importData} onClose={() => setImportData(null)} closeButtonProps={{ 'aria-label': t('common.close') }} title={t('workflows.import')} centered>
        <Text size="sm">{t('workflows.importConfirm')}</Text>
        <Group justify="flex-end" mt="md">
          <Button variant="default" onClick={() => setImportData(null)}>{t('common.cancel')}</Button>
          <Button color="red" loading={doImport.isPending} onClick={() => doImport.mutate()}>{t('workflows.importDo')}</Button>
        </Group>
      </Modal>
    </Stack>
  )
}

function Machine({ detail, lang, onEdit, onChanged }: { detail: MachineDetail; lang: 'it' | 'en'; onEdit: (t: TransitionInfo) => void; onChanged: (d?: MachineDetail) => void }) {
  const { t } = useTranslation()
  const stateLabel = (s: string) => t(`states.${detail.entity}.${s}`, { defaultValue: s })
  const perm = (p?: string) => t(`workflows.perm.${p ?? 'transition'}`)
  return (
    <Stack>
      {detail.issues.map((i) => (
        <Notice key={`${i.code}-${i.state}`} tone={i.level === 'error' ? 'critical' : 'warn'} role={i.level === 'error' ? 'alert' : 'status'}>
          <Text size="sm">{t(`workflows.issue.${i.code}`, { state: stateLabel(i.state) })}</Text>
        </Notice>
      ))}
      <Tabs defaultValue="transitions" keepMounted={false}>
        <Tabs.List mb="md">
          <Tabs.Tab value="transitions">{t('workflows.tabTransitions')}</Tabs.Tab>
          <Tabs.Tab value="labels">{t('workflows.tabLabels')}</Tabs.Tab>
          <Tabs.Tab value="history">{t('workflows.tabHistory')}</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="transitions">
          <Stack>
            <div style={{ overflowX: 'auto' }}><StateDiagram detail={detail} stateLabel={stateLabel} /></div>
            <Text size="xs" c="dimmed">{t('workflows.legend')}</Text>
            <Table.ScrollContainer minWidth={760}>
              <Table verticalSpacing="xs">
                <Table.Thead><Table.Tr>
                  <Table.Th>{t('workflows.colTransition')}</Table.Th><Table.Th>{t('workflows.colPermission')}</Table.Th>
                  <Table.Th>{t('workflows.colRules')}</Table.Th><Table.Th>{t('workflows.colStatus')}</Table.Th><Table.Th />
                </Table.Tr></Table.Thead>
                <Table.Tbody>
                  {detail.transitions.map((tr) => {
                    const o = tr.override
                    const name = `${tr.sources.map(stateLabel).join(' / ')} → ${stateLabel(tr.to)}`
                    return (
                      <Table.Tr key={tr.key}>
                        <Table.Td><Text size="sm" fw={500}>{name}</Text>{o?.label?.[lang] && <Text size="xs" c="dimmed">{t('workflows.buttonShown', { label: o.label[lang] })}</Text>}</Table.Td>
                        <Table.Td><Text size="sm">{perm(tr.effective.enabled ? tr.effective.permission : tr.base.permission)}</Text>
                          {o?.permission && <Text size="xs" c="dimmed">{t('workflows.codeHas', { perm: perm(tr.base.permission) })}</Text>}</Table.Td>
                        <Table.Td>
                          <Group gap={4}>
                            {(tr.base.has_guard || tr.base.has_effects) && <Badge variant="light" color="gray" leftSection={<IconLock size={11} />}>{t('workflows.inCode')}</Badge>}
                            {(tr.base.note_required || o?.note_required) && <Badge variant="light" color="gray">{t('workflows.badgeNote')}</Badge>}
                            {!!o?.required_fields.length && <Badge variant="light" color="gray">{t('workflows.badgeFields', { count: o.required_fields.length })}</Badge>}
                            {o?.segregation && <Badge variant="light" color="gray">{t('workflows.badgeSeg')}</Badge>}
                            {(!!o?.approver_roles.length || !!o?.approver_field) && <Badge variant="light" color="gray">{t('workflows.badgeApprovers')}</Badge>}
                            {!!o?.effects.length && <Badge variant="light" color="gray">{t('workflows.badgeEffects', { count: o.effects.length })}</Badge>}
                          </Group>
                        </Table.Td>
                        <Table.Td>
                          {!tr.effective.enabled ? <StatusChip tone="neutral" size="sm">{t('workflows.disabled')}</StatusChip>
                            : o ? <StatusChip tone="info" size="sm">{t('workflows.customized')}</StatusChip> : <StatusChip tone="neutral" size="sm">{t('workflows.default')}</StatusChip>}
                        </Table.Td>
                        <Table.Td><Button size="xs" variant="default" aria-label={t('workflows.editTransition', { name })} onClick={() => onEdit(tr)}>{t('workflows.edit')}</Button></Table.Td>
                      </Table.Tr>
                    )
                  })}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          </Stack>
        </Tabs.Panel>
        <Tabs.Panel value="labels"><StateLabelsEditor detail={detail} stateLabel={stateLabel} onChanged={onChanged} /></Tabs.Panel>
        <Tabs.Panel value="history"><History entity={detail.entity} stateLabel={stateLabel} /></Tabs.Panel>
      </Tabs>
    </Stack>
  )
}

function StateLabelsEditor({ detail, stateLabel, onChanged }: { detail: MachineDetail; stateLabel: (s: string) => string; onChanged: (d?: MachineDetail) => void }) {
  const { t } = useTranslation()
  const [vals, setVals] = useState<Record<string, Labels>>(() => ({ ...detail.state_labels }))
  const [error, setError] = useState<string | null>(null)
  const save = useMutation({
    mutationFn: () => api<MachineDetail>(`/workflows/machines/${detail.entity}/labels/`, { method: 'PUT', body: { labels: Object.fromEntries(detail.states.map((s) => [s, vals[s] ?? {}])) } }),
    onSuccess: (d) => { setError(null); onChanged(d); notifications.show({ color: 'green', message: t('entity.saved') }) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  return (
    <Stack>
      <Text size="sm" c="dimmed">{t('workflows.labelsHelp')}</Text>
      <Table.ScrollContainer minWidth={560}>
        <Table verticalSpacing="xs">
          <Table.Thead><Table.Tr><Table.Th>{t('workflows.colState')}</Table.Th><Table.Th>{t('workflows.labelIt')}</Table.Th><Table.Th>{t('workflows.labelEn')}</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {detail.states.map((s) => (
              <Table.Tr key={s}>
                <Table.Td><Text size="sm">{stateLabel(s)}</Text><Text size="xs" c="dimmed">{s}</Text></Table.Td>
                {(['it', 'en'] as const).map((lng) => (
                  <Table.Td key={lng}><TextInput size="xs" maxLength={60} aria-label={`${stateLabel(s)} (${lng})`} value={vals[s]?.[lng] ?? ''}
                    onChange={(e) => setVals({ ...vals, [s]: { ...vals[s], [lng]: e.currentTarget.value } })} /></Table.Td>
                ))}
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {error && <Text c="red" size="sm" role="alert">{error}</Text>}
      <Group><Button loading={save.isPending} onClick={() => save.mutate()}>{t('common.save')}</Button></Group>
    </Stack>
  )
}

function History({ entity, stateLabel }: { entity: string; stateLabel: (s: string) => string }) {
  const { t, i18n } = useTranslation()
  const q = useQuery({ queryKey: ['workflow-history', entity], queryFn: () => api<{ results: HistoryRow[] }>(`/workflows/machines/${entity}/history/`) })
  if (q.data && q.data.results.length === 0) return <EmptyState title={t('workflows.noHistoryTitle')} text={t('workflows.noHistoryText')} />
  return (
    <Table.ScrollContainer minWidth={560}>
      <Table verticalSpacing="xs">
        <Table.Thead><Table.Tr><Table.Th>{t('workflows.colWhen')}</Table.Th><Table.Th>{t('workflows.colWho')}</Table.Th><Table.Th>{t('workflows.colWhat')}</Table.Th><Table.Th>{t('workflows.colChange')}</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>
          {(q.data?.results ?? []).map((r) => {
            const s = r.snapshot as { transition?: string; state?: string }
            const what = s.transition
              ? s.transition.split('>').map((p, i) => (i === 0 ? p.split('|').map(stateLabel).join(' / ') : stateLabel(p))).join(' → ')
              : t('workflows.stateLabel', { state: stateLabel(s.state ?? '') })
            return (
              <Table.Tr key={`${r.version}-${r.created_at}-${what}`}>
                <Table.Td>{new Date(r.created_at).toLocaleString(i18n.language)}</Table.Td>
                <Table.Td>{r.user}</Table.Td>
                <Table.Td>{what}</Table.Td>
                <Table.Td>{t(`workflows.action.${r.action}`)}{r.changes.length > 0 && r.action === 'update' ? `: ${r.changes.join(', ')}` : ''}</Table.Td>
              </Table.Tr>
            )
          })}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  )
}
