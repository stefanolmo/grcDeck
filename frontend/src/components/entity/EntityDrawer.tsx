import { Alert, Badge, Button, Drawer, Group, Loader, Modal, MultiSelect, Stack, Tabs, Text, TextInput, Textarea, Timeline, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconAlertCircle } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Entity, type EntityMeta, type FileInfo, type Revision } from '../../api'
import { errorMessage } from '../../errors'
import { useLabel, useMeta } from '../../meta'
import { EmptyState } from '../ui/EmptyState'
import { StatusChip } from '../ui/StatusChip'
import { Notice } from '../ui/Notice'
import { ConnectionSelect } from './ConnectionSelect'
import { FieldInput, toWriteValue } from './FieldInput'
import { ModelFieldInput } from './ModelFieldInput'
import { ActionDiary } from '../tasks/ActionDiary'
import { AttuazionePanel } from '../compliance/AttuazionePanel'
import { ExceptionsEditor } from '../compliance/ExceptionsEditor'
import { LinksEditor } from '../compliance/LinksEditor'
import { useAuth } from '../../auth'
import { MeasuresPanel } from '../risk/MeasuresPanel'
import { PlanTransitions } from '../risk/PlanTransitions'
import { SupportPanel } from '../risk/SupportPanel'
import { TransitionBar } from './TransitionBar'
import { VersionsPanel } from '../policies/VersionsPanel'
import { DistributionPanel } from '../policies/DistributionPanel'
import { RelationsPanel } from './RelationsPanel'
import { AssessmentPanel } from '../suppliers/AssessmentPanel'
import { ContractPanel } from '../suppliers/ContractPanel'
import { SupplierSummary } from '../suppliers/SupplierSummary'
import { IncidentCountdown, IncidentPanel } from '../incidents/IncidentPanel'
import { AuditPanel } from '../audit/AuditPanel'
import { FindingPanel } from '../audit/FindingPanel'
import { ProgramPanel } from '../audit/ProgramPanel'
import { ActivityPanel } from '../bcm/ActivityPanel'
import { PlanPanel, TestPanel, TestProgramPanel } from '../bcm/ContinuityPanels'
import { DependenciesPanel } from '../bcm/DependenciesPanel'
import { SystemBiaPanel } from '../bcm/SystemBiaPanel'
import { BreachPanel, DpiaPanel, ProcessingPanel, RequestPanel } from '../privacy/PrivacyPanels'

/** Campi di modello di servizio, non utili in scheda (calcolati e sempre in sola lettura o gestiti da una vista dedicata). */
const HIDDEN_FIELDS: Record<string, string[]> = {
  assessment_instance: ['period_key', 'deadline_days', 'reminder_every_days', 'escalation_after_days', 'escalation_role', 'recipient_contact', 'template_version', 'response', 'rule_code', 'recipient_kind'],
}

interface Props {
  meta: EntityMeta
  id: string | 'new'
  onClose: () => void
  initialFields?: Record<string, unknown> // valori iniziali dei campi di modello per un elemento nuovo
}

type Dir = { id: string; email: string; full_name: string }
interface FormState {
  name: string
  description: string
  mf: Record<string, unknown>
  cf: Record<string, unknown>
  conns: Record<string, string[]>
  resp: string[]
}

export function EntityDrawer({ meta, id, onClose, initialFields }: Props) {
  const { t, i18n } = useTranslation()
  const label = useLabel()
  const qc = useQueryClient()
  const all = useMeta().data ?? []
  const { user: me } = useAuth()
  const isNew = id === 'new'
  const canEdit = meta.permissions.includes('edit') || (isNew && meta.permissions.includes('create'))
  const canDelete = !isNew && meta.permissions.includes('delete')

  const entity = useQuery({
    queryKey: ['entity', meta.key, id],
    enabled: !isNew,
    retry: false,
    queryFn: () => api<Entity>(`${meta.path}/${id}/`),
  })
  const directory = useQuery({ queryKey: ['directory'], queryFn: () => api<Dir[]>('/directory/users'), staleTime: 60_000 })

  // Stato di partenza: dall'elemento caricato, o dai valori di default per un elemento nuovo.
  const initial: FormState | null = useMemo(() => {
    if (isNew) {
      const cf: Record<string, unknown> = {}
      for (const d of meta.custom_fields) if (d.default != null) cf[d.name] = d.default
      return { name: '', description: '', mf: { ...(initialFields ?? {}) }, cf, conns: {}, resp: [] }
    }
    const e = entity.data
    return e ? { name: e.name, description: e.description, mf: e.fields ?? {}, cf: e.custom_fields, conns: e.connections, resp: e.responsible_users.map((u) => u.id) } : null
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isNew, entity.data, meta, JSON.stringify(initialFields)])

  const [form, setForm] = useState<FormState | null>(null)
  const [tab, setTab] = useState<string>('details')
  const [error, setError] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [confirmDiscard, setConfirmDiscard] = useState(false)

  useEffect(() => { setForm(initial); setError(null) }, [initial])

  const dirty = !!form && !!initial && JSON.stringify(form) !== JSON.stringify(initial)
  const patch = (p: Partial<FormState>) => setForm((f) => (f ? { ...f, ...p } : f))
  // La conferma si apre dopo l'evento corrente: altrimenti lo stesso Esc che chiude la scheda
  // verrebbe letto anche dalla finestra appena montata, che si chiuderebbe subito.
  const requestClose = () => (dirty ? void setTimeout(() => setConfirmDiscard(true), 0) : onClose())

  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: ['entities', meta.key] })
    void qc.invalidateQueries({ queryKey: ['entity', meta.key] })
    void qc.invalidateQueries({ queryKey: ['history', meta.key] })
    void qc.invalidateQueries({ queryKey: ['relations'] })
    void qc.invalidateQueries({ queryKey: ['global-search'] })
    void qc.invalidateQueries({ queryKey: ['conn-search'] })
    void qc.invalidateQueries({ queryKey: ['conn-selected'] })
  }

  const save = useMutation({
    mutationFn: () => {
      if (!form) throw new Error('no form')
      const customFields: Record<string, unknown> = {}
      for (const d of meta.custom_fields) customFields[d.name] = toWriteValue(d, form.cf[d.name])
      const modelFields: Record<string, unknown> = {}
      for (const f of meta.fields) {
        if (!f.editable) continue
        modelFields[f.name] = f.type === 'files' ? ((form.mf[f.name] as FileInfo[] | undefined) ?? []).map((x) => x.id)
          : f.type === 'ref' ? (form.mf[f.name] as { id: string } | null)?.id ?? null : form.mf[f.name] ?? null
      }
      const body: Record<string, unknown> = {
        fields: modelFields, name: form.name, description: form.description, custom_fields: customFields, connections: form.conns, responsible_users: form.resp,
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

  const title = isNew ? t(`entityNew.${meta.key}`)
    : entity.data ? `${entity.data.code} ${entity.data.name}` : '…'
  const hasFields = meta.custom_fields.length > 0

  return (
    <Drawer closeButtonProps={{ 'aria-label': t('common.close') }} opened onClose={requestClose} position="right" size="xl" title={title} padding="lg">
      {!isNew && entity.isLoading && <Loader />}
      {!isNew && entity.isError && (
        <EmptyState icon={<IconAlertCircle size={22} stroke={1.6} />} title={t('entity.notFoundTitle')} text={t('entity.notFoundText')}
          actions={[{ label: t('common.close'), onClick: onClose }]} />
      )}
      {form && (isNew || entity.data) && (
        <>
        {!isNew && meta.key === 'incident' && <IncidentCountdown incidentId={id} />}
        <Tabs value={tab} onChange={(v) => v && setTab(v)}>
          <Tabs.List mb="md">
            <Tabs.Tab value="details">{t('entity.details')}</Tabs.Tab>
            {!isNew && <Tabs.Tab value="relations">{t('entity.relations')}</Tabs.Tab>}
            {!isNew && meta.key === 'action' && <Tabs.Tab value="diary">{t('tasks.diary')}</Tabs.Tab>}
            {!isNew && meta.key === 'requirement' && <Tabs.Tab value="attuazione">{t('compliance.tabAttuazione')}</Tabs.Tab>}
            {!isNew && meta.key === 'requirement' && <Tabs.Tab value="risks">{t('compliance.tabRisks')}</Tabs.Tab>}
            {!isNew && meta.key === 'risk_scenario' && <Tabs.Tab value="requirements">{t('compliance.tabRequirements')}</Tabs.Tab>}
            {!isNew && meta.key === 'risk_assessment' && <Tabs.Tab value="support">{t('risk.tabSupport')}</Tabs.Tab>}
            {!isNew && meta.key === 'treatment_item' && <Tabs.Tab value="measures">{t('risk.tabMeasures')}</Tabs.Tab>}
            {!isNew && meta.key === 'requirement_status' && <Tabs.Tab value="exceptions">{t('compliance.tabExceptions')}</Tabs.Tab>}
            {!isNew && meta.key === 'continuity_plan' && <Tabs.Tab value="plan">{t('continuity.tabPlan')}</Tabs.Tab>}
            {!isNew && meta.key === 'continuity_test' && <Tabs.Tab value="test">{t('continuity.tabTest')}</Tabs.Tab>}
            {!isNew && meta.key === 'continuity_test_program' && <Tabs.Tab value="testprogram">{t('continuity.tabProgram')}</Tabs.Tab>}
            {!isNew && meta.key === 'process' && <Tabs.Tab value="activity">{t('bcm.tabActivity')}</Tabs.Tab>}
            {!isNew && meta.key === 'system' && <Tabs.Tab value="systembia">{t('bcm.tabSystem')}</Tabs.Tab>}
            {!isNew && (meta.key === 'system' || meta.key === 'site' || (meta.key === 'organization' && entity.data?.custom_fields?.kind === 'supplier')) && <Tabs.Tab value="deps">{t('bcm.deps.tab')}</Tabs.Tab>}
            {!isNew && meta.key === 'processing_activity' && <Tabs.Tab value="processing">{t('privacy.tabProcessing')}</Tabs.Tab>}
            {!isNew && meta.key === 'dpia' && <Tabs.Tab value="dpia">{t('privacy.tabDpia')}</Tabs.Tab>}
            {!isNew && meta.key === 'data_breach' && <Tabs.Tab value="breach">{t('privacy.tabBreach')}</Tabs.Tab>}
            {!isNew && meta.key === 'data_subject_request' && <Tabs.Tab value="request">{t('privacy.tabRequest')}</Tabs.Tab>}
            {!isNew && meta.key === 'audit' && <Tabs.Tab value="audit">{t('audit.tabAudit')}</Tabs.Tab>}
            {!isNew && meta.key === 'finding' && <Tabs.Tab value="finding">{t('audit.tabFinding')}</Tabs.Tab>}
            {!isNew && meta.key === 'audit_program' && <Tabs.Tab value="program">{t('audit.tabProgram')}</Tabs.Tab>}
            {!isNew && meta.key === 'incident' && <Tabs.Tab value="incident">{t('incidents.tabNotifications')}</Tabs.Tab>}
            {!isNew && meta.key === 'contract' && <Tabs.Tab value="supply">{t('suppliers.tabSupply')}</Tabs.Tab>}
            {!isNew && meta.key === 'assessment_instance' && <Tabs.Tab value="assessment">{t('suppliers.tabAssessment')}</Tabs.Tab>}
            {!isNew && meta.key === 'organization' && entity.data?.custom_fields?.kind === 'supplier' && <Tabs.Tab value="supplier">{t('suppliers.tabSupplier')}</Tabs.Tab>}
            {!isNew && meta.key === 'document' && <Tabs.Tab value="versions">{t('policies.tabVersions')}</Tabs.Tab>}
            {!isNew && meta.key === 'document' && <Tabs.Tab value="distribution">{t('policies.tabDistribution')}</Tabs.Tab>}
            {!isNew && <Tabs.Tab value="history">{t('entity.history')}</Tabs.Tab>}
          </Tabs.List>

          <Tabs.Panel value="details">
            {!isNew && meta.fields.some((f) => f.name === 'status' && !f.editable) && (
              meta.key === 'treatment_plan' ? <PlanTransitions meta={meta} planId={id} onChanged={invalidate} /> : <TransitionBar meta={meta} id={id} onChanged={invalidate} />
            )}
            <form onSubmit={(ev: FormEvent) => { ev.preventDefault(); save.mutate() }}>
              <Stack gap="xl">
                <Stack gap="sm">
                  <Title order={5}>{t('entity.sectionInfo')}</Title>
                  <TextInput label={t('entity.name')} required disabled={!canEdit} value={form.name}
                    onChange={(e) => patch({ name: e.currentTarget.value })} maxLength={255} />
                  <Textarea label={t('entity.description')} autosize minRows={2} disabled={!canEdit}
                    value={form.description} onChange={(e) => patch({ description: e.currentTarget.value })} />
                  <MultiSelect label={t('entity.responsible')} searchable clearable disabled={!canEdit}
                    data={(directory.data ?? []).map((u) => ({ value: u.id, label: u.full_name === u.email ? u.email : `${u.full_name} (${u.email})` }))}
                    value={form.resp} onChange={(v) => patch({ resp: v })} />
                </Stack>

                {meta.fields.length > 0 && (
                  <Stack gap="sm">
                    <Title order={5}>{t('entity.sectionDetails')}</Title>
                    {form.mf.bia_criticality_source === 'manual' && (
                      <Notice tone="warn" role="status">{t('fields.system.manualWarning')}</Notice>
                    )}
                    {meta.fields.filter((f) => !HIDDEN_FIELDS[meta.key]?.includes(f.name)).map((f) => (
                      <ModelFieldInput key={f.name} entity={meta.key} def={f} value={form.mf[f.name]} disabled={!canEdit}
                        onChange={(v) => setForm((x) => (x ? { ...x, mf: { ...x.mf, [f.name]: v } } : x))} />
                    ))}
                  </Stack>
                )}

                {hasFields && (
                  <Stack gap="sm">
                    <Title order={5}>{t('entity.sectionFields')}</Title>
                    {meta.custom_fields.map((d) => (
                      <FieldInput key={d.name} def={d} value={form.cf[d.name]} disabled={!canEdit}
                        onChange={(v) => setForm((f) => (f ? { ...f, cf: { ...f.cf, [d.name]: v } } : f))}
                        onError={(e) => setError(errorMessage(t, e))} />
                    ))}
                  </Stack>
                )}

                {meta.connections.length > 0 && (
                  <Stack gap="sm">
                    <Title order={5}>{t('entity.connections')}</Title>
                    {meta.connections.map((c) => (
                      <ConnectionSelect key={c.key} conn={c} target={all.find((m) => m.key === c.target)}
                        value={form.conns[c.key] ?? []} disabled={!canEdit} excludeId={isNew ? undefined : id}
                        onChange={(v) => setForm((f) => (f ? { ...f, conns: { ...f.conns, [c.key]: v } } : f))} />
                    ))}
                  </Stack>
                )}

                {error && <Alert color="red" role="alert">{error}</Alert>}
              </Stack>

              <div className="grace-sticky-footer">
                <Group justify="space-between" wrap="nowrap">
                  <Group gap="sm" wrap="nowrap">
                    {canDelete && <Button color="red" variant="subtle" onClick={() => setConfirmDelete(true)}>{t('entity.delete')}</Button>}
                    {dirty && <StatusChip tone="warn" size="sm">{t('entity.unsaved')}</StatusChip>}
                  </Group>
                  <Group wrap="nowrap">
                    <Button variant="default" onClick={requestClose}>{dirty ? t('common.cancel') : t('common.close')}</Button>
                    {canEdit && <Button type="submit" loading={save.isPending} disabled={!isNew && !dirty}>{t('common.save')}</Button>}
                  </Group>
                </Group>
              </div>
            </form>
          </Tabs.Panel>

          {!isNew && entity.data && (
            <Tabs.Panel value="relations">
              <RelationsPanel meta={meta} id={id} name={entity.data.name} incrementalId={entity.data.incremental_id}
                onGoToDetails={() => setTab('details')} />
            </Tabs.Panel>
          )}
          {!isNew && meta.key === 'requirement' && entity.data && (
            <Tabs.Panel value="attuazione"><AttuazionePanel requirement={entity.data} /></Tabs.Panel>
          )}
          {!isNew && meta.key === 'requirement' && (
            <Tabs.Panel value="risks"><LinksEditor side="requirement" entityId={id} path={meta.path} canEdit={meta.permissions.includes('edit')} /></Tabs.Panel>
          )}
          {!isNew && meta.key === 'risk_scenario' && (
            <Tabs.Panel value="requirements"><LinksEditor side="scenario" entityId={id} path={meta.path} canEdit={meta.permissions.includes('edit')} /></Tabs.Panel>
          )}
          {!isNew && meta.key === 'risk_assessment' && (
            <Tabs.Panel value="support"><SupportPanel assessmentId={id} /></Tabs.Panel>
          )}
          {!isNew && meta.key === 'treatment_item' && (
            <Tabs.Panel value="measures"><MeasuresPanel itemId={id} canEdit={meta.permissions.includes('edit')} /></Tabs.Panel>
          )}
          {!isNew && meta.key === 'requirement_status' && (
            <Tabs.Panel value="exceptions"><ExceptionsEditor statusId={id} canEdit={meta.permissions.includes('edit')} /></Tabs.Panel>
          )}
          {!isNew && meta.key === 'continuity_plan' && entity.data && <Tabs.Panel value="plan"><PlanPanel meta={meta} entity={entity.data} /></Tabs.Panel>}
          {!isNew && meta.key === 'continuity_test' && entity.data && <Tabs.Panel value="test"><TestPanel meta={meta} entity={entity.data} /></Tabs.Panel>}
          {!isNew && meta.key === 'continuity_test_program' && entity.data && <Tabs.Panel value="testprogram"><TestProgramPanel meta={meta} entity={entity.data} /></Tabs.Panel>}
          {!isNew && meta.key === 'process' && entity.data && <Tabs.Panel value="activity"><ActivityPanel meta={meta} entity={entity.data} /></Tabs.Panel>}
          {!isNew && (meta.key === 'system' || meta.key === 'site' || meta.key === 'organization') && entity.data && <Tabs.Panel value="deps"><DependenciesPanel kind={meta.key === 'system' ? 'system' : meta.key === 'site' ? 'site' : 'supplier'} id={id} /></Tabs.Panel>}
          {!isNew && meta.key === 'system' && entity.data && <Tabs.Panel value="systembia"><SystemBiaPanel meta={meta} entity={entity.data} /></Tabs.Panel>}
          {!isNew && meta.key === 'processing_activity' && entity.data && <Tabs.Panel value="processing"><ProcessingPanel meta={meta} entity={entity.data} /></Tabs.Panel>}
          {!isNew && meta.key === 'dpia' && entity.data && <Tabs.Panel value="dpia"><DpiaPanel meta={meta} entity={entity.data} /></Tabs.Panel>}
          {!isNew && meta.key === 'data_breach' && entity.data && <Tabs.Panel value="breach"><BreachPanel entity={entity.data} /></Tabs.Panel>}
          {!isNew && meta.key === 'data_subject_request' && entity.data && <Tabs.Panel value="request"><RequestPanel meta={meta} entity={entity.data} /></Tabs.Panel>}
          {!isNew && meta.key === 'audit' && entity.data && <Tabs.Panel value="audit"><AuditPanel meta={meta} entity={entity.data} /></Tabs.Panel>}
          {!isNew && meta.key === 'finding' && entity.data && <Tabs.Panel value="finding"><FindingPanel meta={meta} entity={entity.data} /></Tabs.Panel>}
          {!isNew && meta.key === 'audit_program' && <Tabs.Panel value="program"><ProgramPanel programId={id} /></Tabs.Panel>}
          {!isNew && meta.key === 'incident' && entity.data && <Tabs.Panel value="incident"><IncidentPanel meta={meta} entity={entity.data} /></Tabs.Panel>}
          {!isNew && meta.key === 'contract' && <Tabs.Panel value="supply"><ContractPanel contractId={id} /></Tabs.Panel>}
          {!isNew && meta.key === 'assessment_instance' && entity.data && <Tabs.Panel value="assessment"><AssessmentPanel meta={meta} entity={entity.data} /></Tabs.Panel>}
          {!isNew && meta.key === 'organization' && <Tabs.Panel value="supplier"><SupplierSummary organizationId={id} /></Tabs.Panel>}
          {!isNew && meta.key === 'document' && entity.data && (
            <Tabs.Panel value="versions"><VersionsPanel document={entity.data} canEdit={meta.permissions.includes('edit')} /></Tabs.Panel>
          )}
          {!isNew && meta.key === 'document' && (
            <Tabs.Panel value="distribution"><DistributionPanel documentId={id} /></Tabs.Panel>
          )}
          {!isNew && meta.key === 'action' && entity.data && (
            <Tabs.Panel value="diary">
              <ActionDiary path={meta.path} id={id} canWrite={meta.permissions.includes('edit') || entity.data.fields.assignee === me?.id} />
            </Tabs.Panel>
          )}
          {!isNew && (
            <Tabs.Panel value="history">
              <History meta={meta} id={id} lang={i18n.resolvedLanguage ?? 'it'} label={label} />
            </Tabs.Panel>
          )}
        </Tabs>
        </>
      )}

      <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened={confirmDelete} onClose={() => setConfirmDelete(false)} title={t('entity.delete')} centered>
        <Text size="sm" mb="md">{t('entity.deleteConfirm')}</Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={() => setConfirmDelete(false)}>{t('common.cancel')}</Button>
          <Button color="red" loading={remove.isPending} onClick={() => remove.mutate()}>{t('entity.delete')}</Button>
        </Group>
      </Modal>
      <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened={confirmDiscard} onClose={() => setConfirmDiscard(false)} title={t('entity.discardTitle')} centered>
        <Text size="sm" mb="md">{t('entity.discardText')}</Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={() => setConfirmDiscard(false)}>{t('entity.keepEditing')}</Button>
          <Button color="red" onClick={() => { setConfirmDiscard(false); onClose() }}>{t('entity.discard')}</Button>
        </Group>
      </Modal>
    </Drawer>
  )
}

const ACTION_TONE = { create: 'ok', update: 'info', delete: 'critical', transition: 'warn' } as const

function History({ meta, id, lang, label }: { meta: EntityMeta; id: string; lang: string; label: ReturnType<typeof useLabel> }) {
  const { t } = useTranslation()
  const hist = useQuery({ queryKey: ['history', meta.key, id], queryFn: () => api<Revision[]>(`${meta.path}/${id}/history/`) })
  const describe = (c: string) => {
    if (c.startsWith('custom_fields.')) {
      const d = meta.custom_fields.find((f) => f.name === c.slice(14))
      return d ? label(d.labels, d.name) : c.slice(14)
    }
    if (c.startsWith('fields.')) return t(`fields.${meta.key}.${c.slice(7)}`, { defaultValue: c.slice(7) })
    if (c.startsWith('connections.')) {
      const k = c.slice(12)
      const conn = meta.connections.find((x) => x.key === k)
      return conn ? label(conn.labels, k) : k
    }
    return t(`entity.field.${c}`, { defaultValue: c })
  }
  if (hist.isLoading) return <Loader />
  if (!hist.data?.length) return <EmptyState icon={<IconAlertCircle size={22} stroke={1.6} />} title={t('entity.historyEmpty')} />
  return (
    <Timeline active={0} bulletSize={14} lineWidth={2}>
      {hist.data.map((r) => (
        <Timeline.Item key={r.version} title={
          <Group gap="xs">
            <Badge size="sm" variant="default">v{r.version}</Badge>
            <StatusChip tone={ACTION_TONE[r.action]} size="sm">{t(`entity.action.${r.action}`)}</StatusChip>
          </Group>}>
          <Text size="xs" c="dimmed">{r.user || '—'} · {new Date(r.created_at).toLocaleString(lang)}</Text>
          {(r.action === 'update' || r.action === 'transition') && <Text size="xs" mt={2}>{r.changes.map(describe).join(', ')}</Text>}
          {r.note && <Text size="xs" mt={2} fs="italic">{t('entity.note')}: {r.note}</Text>}
        </Timeline.Item>
      ))}
    </Timeline>
  )
}
