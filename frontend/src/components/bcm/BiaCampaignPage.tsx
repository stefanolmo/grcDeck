import { Anchor, Button, Group, Loader, Modal, Progress, Select, Stack, Table, Tabs, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconDownload, IconPlus } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, type Entity, type Page } from '../../api'
import { useCatalog } from '../../catalogs'
import { formatDuration } from '../../duration'
import { errorMessage } from '../../errors'
import { useMeta } from '../../meta'
import { TransitionBar } from '../entity/TransitionBar'
import { EmptyState } from '../ui/EmptyState'
import { Notice } from '../ui/Notice'
import { StatusChip } from '../ui/StatusChip'
import { BiaChip, useCatalogLabel } from './common'
import { BiaRecordEditor } from './BiaRecordEditor'

interface Overview {
  id: string; code: string; status: string; due_date: string | null; start_date: string | null; coordinator: string | null; can_coordinate: boolean
  areas: { unit_id: string | null; unit: string | null; owners: { id: string; name: string }[]; to_fill: number; filling: number; validated: number; total: number }[]
  totals: { to_fill: number; filling: number; validated: number; total: number }
}
interface SystemRow {
  system_id: string; code: string; name: string; criticality: string | null; source: string | null
  served: { id: string; code: string; name: string; rto_reference: number | null }[]
  rto_min: number | null; rpo_min: number | null; psnc: boolean; nis2: boolean; relevance_category: string | null; mitigation_level: string | null
}
const TABS = ['progress', 'records', 'systems', 'coherence'] as const
const STATUS_TONE = { to_fill: 'neutral', filling: 'info', validated: 'ok' } as const

/** Pagina della campagna BIA: avanzamento per area, schede, sistemi (§12.6ter) e coerenza. */
export function BiaCampaignPage() {
  const { t } = useTranslation()
  const { campaignId = '' } = useParams()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const meta = useMeta().data?.find((m) => m.key === 'bia_campaign')
  const [params, setParams] = useSearchParams()
  const tab = (TABS as readonly string[]).includes(params.get('tab') ?? '') ? (params.get('tab') as (typeof TABS)[number]) : 'progress'
  const camp = useQuery({ queryKey: ['entity', 'bia_campaign', campaignId], queryFn: () => api<Entity>(`/bcm/campaigns/${campaignId}/`) })
  const ov = useQuery({ queryKey: ['bia-overview', campaignId], queryFn: () => api<Overview>(`/bcm/campaigns/${campaignId}/overview/`) })
  const [adding, setAdding] = useState(false)
  const refresh = () => { for (const k of ['entity', 'bia-overview', 'bia-records', 'bia-systems', 'bia-coherence', 'entities']) void qc.invalidateQueries({ queryKey: [k] }) }
  if (!meta || camp.isLoading) return <Loader />
  if (camp.isError || !camp.data) return <EmptyState title={t('entity.notFoundTitle')} text={t('entity.notFoundText')} actions={[{ label: t('bcm.backToCampaigns'), onClick: () => navigate('/bcm/campaigns') }]} />
  const c = camp.data
  const f = c.fields as Record<string, unknown>
  const status = String(f.status)
  const setTab = (v: string | null) => v && setParams((p) => { const n = new URLSearchParams(p); n.set('tab', v); n.delete('record'); return n }, { replace: true })
  return (
    <Stack>
      <Anchor component="button" type="button" size="sm" onClick={() => navigate('/bcm/campaigns')} ta="left">← {t('bcm.backToCampaigns')}</Anchor>
      <Group justify="space-between" align="flex-start">
        <Stack gap={2}>
          <Group gap="sm"><Title order={2}>{String(f.code)}</Title><StatusChip tone={status === 'closed' ? 'neutral' : status === 'draft' ? 'info' : 'ok'}>{t(`states.bia_campaign.${status}`)}</StatusChip></Group>
          <Text size="sm" c="dimmed">
            {t('fields.bia_campaign.year')} {String(f.year)}{ov.data?.coordinator ? ` · ${t('fields.bia_campaign.coordinator')}: ${ov.data.coordinator}` : ''}{f.due_date ? ` · ${t('fields.bia_campaign.due_date')}: ${new Date(`${String(f.due_date)}T00:00:00`).toLocaleDateString()}` : ''}
          </Text>
        </Stack>
        <Group>
          {status !== 'closed' && meta.permissions.includes('edit') && <Button variant="default" leftSection={<IconPlus size={16} />} onClick={() => setAdding(true)}>{t('bcm.addActivity')}</Button>}
          {status !== 'draft' && <Button component="a" variant="default" leftSection={<IconDownload size={16} />} href={`/api/bcm/campaigns/${c.id}/export/`}>{t('bcm.exportExcel')}</Button>}
        </Group>
      </Group>
      <TransitionBar meta={meta} id={c.id} onChanged={refresh} />
      {status === 'draft' && <EmptyState title={t('bcm.draftTitle')} text={t('bcm.draftText')} />}
      {status !== 'draft' && (
        <Tabs value={tab} onChange={setTab}>
          <Tabs.List mb="md">{TABS.map((k) => <Tabs.Tab key={k} value={k}>{t(`bcm.camp.${k}`)}</Tabs.Tab>)}</Tabs.List>
          <Tabs.Panel value="progress"><ProgressTab ov={ov.data} onUnit={(u) => setParams({ tab: 'records', unit: u ?? '' })} /></Tabs.Panel>
          <Tabs.Panel value="records"><RecordsTab campaignId={c.id} unit={params.get('unit')} open={params.get('record')} setOpen={(id) => setParams((p) => { const n = new URLSearchParams(p); if (id) n.set('record', id); else n.delete('record'); return n }, { replace: !id })} /></Tabs.Panel>
          <Tabs.Panel value="systems"><SystemsTab campaignId={c.id} /></Tabs.Panel>
          <Tabs.Panel value="coherence"><CampaignCoherence campaignId={c.id} /></Tabs.Panel>
        </Tabs>
      )}
      <AddActivityModal campaignId={c.id} opened={adding} onClose={() => setAdding(false)} onDone={() => { setAdding(false); refresh() }} />
    </Stack>
  )
}

function ProgressTab({ ov, onUnit }: { ov?: Overview; onUnit: (unit: string | null) => void }) {
  const { t } = useTranslation()
  if (!ov) return <Loader />
  const tot = ov.totals
  const pct = tot.total ? Math.round((tot.validated / tot.total) * 100) : 0
  return (
    <Stack>
      <Group gap="md"><Progress value={pct} w={260} aria-label={t('bcm.progress')} /><Text size="sm">{t('bcm.progressText', { done: tot.validated, total: tot.total, pct })}</Text></Group>
      {tot.total === 0 && <EmptyState title={t('bcm.noRecordsTitle')} text={t('bcm.noRecordsText')} />}
      {tot.total > 0 && (
        <Table.ScrollContainer minWidth={640}>
          <Table verticalSpacing="xs">
            <Table.Thead><Table.Tr><Table.Th>{t('bcm.area')}</Table.Th><Table.Th>{t('bcm.owners')}</Table.Th><Table.Th>{t('states.bia_record.to_fill')}</Table.Th><Table.Th>{t('states.bia_record.filling')}</Table.Th><Table.Th>{t('states.bia_record.validated')}</Table.Th><Table.Th /></Table.Tr></Table.Thead>
            <Table.Tbody>
              {ov.areas.map((a) => (
                <Table.Tr key={a.unit_id ?? 'none'}>
                  <Table.Td>{a.unit ?? <Text span c="dimmed">{t('bcm.noArea')}</Text>}</Table.Td>
                  <Table.Td>{a.owners.map((o) => o.name).join(', ') || '—'}</Table.Td>
                  <Table.Td>{a.to_fill}</Table.Td><Table.Td>{a.filling}</Table.Td><Table.Td>{a.validated} / {a.total}</Table.Td>
                  <Table.Td><Button size="xs" variant="default" aria-label={t('bcm.openAreaRecords', { name: a.unit ?? t('bcm.noArea') })} onClick={() => onUnit(a.unit_id)}>{t('bcm.openRecords')}</Button></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
    </Stack>
  )
}

function RecordsTab({ campaignId, unit, open, setOpen }: { campaignId: string; unit: string | null; open: string | null; setOpen: (id: string | null) => void }) {
  const { t } = useTranslation()
  const [status, setStatus] = useState<string | null>(null)
  const q = useQuery({
    queryKey: ['bia-records', campaignId, unit, status],
    queryFn: () => api<Page<Entity>>(`/bcm/records/?page_size=200&f.campaign=${campaignId}${unit ? `&f.owner_unit=${unit}` : ''}${status ? `&f.status=${status}` : ''}`),
  })
  const rows = (q.data?.results ?? []).filter((r) => !r.fields.superseded)
  return (
    <Stack>
      <Group>
        <Select label={t('fields.bia_record.status')} clearable w={220} value={status} onChange={setStatus} data={['to_fill', 'filling', 'validated'].map((s) => ({ value: s, label: t(`states.bia_record.${s}`) }))} />
        {unit && <Text size="sm" mt={22}>{t('bcm.filteredByArea')}</Text>}
      </Group>
      {q.data && rows.length === 0 && <EmptyState title={t('bcm.noRecordsTitle')} text={t('bcm.noRecordsText')} />}
      {rows.length > 0 && (
        <Table.ScrollContainer minWidth={640}>
          <Table verticalSpacing="xs">
            <Table.Thead><Table.Tr><Table.Th>{t('bcm.activity')}</Table.Th><Table.Th>{t('bcm.area')}</Table.Th><Table.Th>{t('fields.bia_record.status')}</Table.Th><Table.Th>{t('bcm.rtoReference')}</Table.Th><Table.Th>{t('bcm.rpo')}</Table.Th><Table.Th /></Table.Tr></Table.Thead>
            <Table.Tbody>
              {rows.map((r) => (
                <Table.Tr key={r.id}>
                  <Table.Td>{r.name}</Table.Td>
                  <Table.Td>{(r.fields.owner_unit as { name?: string } | null)?.name ?? '—'}</Table.Td>
                  <Table.Td><StatusChip size="sm" tone={STATUS_TONE[String(r.fields.status) as keyof typeof STATUS_TONE] ?? 'neutral'}>{t(`states.bia_record.${String(r.fields.status)}`)}</StatusChip></Table.Td>
                  <Table.Td>{formatDuration(r.fields.rto_reference as number | null, t)}</Table.Td>
                  <Table.Td>{formatDuration(r.fields.rpo as number | null, t)}</Table.Td>
                  <Table.Td><Button size="xs" variant="default" aria-label={t('bcm.openRecord', { name: r.name })} onClick={() => setOpen(r.id)}>{t('bcm.openRecordBtn')}</Button></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      {open && <BiaRecordEditor id={open} onClose={() => setOpen(null)} />}
    </Stack>
  )
}

/** Riepilogo per sistema, con le intestazioni della procedura (§12.6ter). In corso è un'anteprima, a campagna chiusa è l'esito congelato. */
function SystemsTab({ campaignId }: { campaignId: string }) {
  const { t } = useTranslation()
  const cat = useCatalogLabel('relevance_categories')
  const levels = useCatalog('mitigation_levels', false)
  const cumulative = (lv: string | null) => { const order = (levels.data?.items ?? []).map((i) => i.code); const n = lv ? order.indexOf(lv) : -1; return n < 0 ? '—' : order.slice(0, n + 1).join('+') }
  const q = useQuery({ queryKey: ['bia-systems', campaignId], queryFn: () => api<{ final: boolean; results: SystemRow[] }>(`/bcm/campaigns/${campaignId}/systems/`) })
  if (!q.data) return <Loader />
  return (
    <Stack>
      <Notice tone={q.data.final ? 'info' : 'warn'} role="status"><Text size="sm">{q.data.final ? t('bcm.systemsFinal') : t('bcm.systemsPreview')}</Text></Notice>
      <Text size="sm" c="dimmed" maw={820}>{t('bcm.systemsHelp')}</Text>
      {q.data.results.length === 0 ? <EmptyState title={t('bcm.noSystemsTitle')} text={t('bcm.noSystemsText')} /> : (
        <Table.ScrollContainer minWidth={1100}>
          <Table verticalSpacing="xs">
            <Table.Thead><Table.Tr>
              <Table.Th>{t('bcm.system')}</Table.Th><Table.Th>{t('bcm.col.served')}</Table.Th><Table.Th>{t('bcm.col.count')}</Table.Th><Table.Th>{t('bcm.col.rtoMin')}</Table.Th><Table.Th>{t('bcm.col.rpo')}</Table.Th>
              <Table.Th>{t('bcm.col.criticality')}</Table.Th><Table.Th>{t('bcm.col.psnc')}</Table.Th><Table.Th>{t('bcm.col.nis2')}</Table.Th><Table.Th>{t('bcm.col.relevance')}</Table.Th><Table.Th>{t('bcm.col.level')}</Table.Th>
            </Table.Tr></Table.Thead>
            <Table.Tbody>
              {q.data.results.map((s) => (
                <Table.Tr key={s.system_id}>
                  <Table.Td><Anchor component={Link} to={`/inventory/systems?open=${s.system_id}`} size="sm">{s.code} {s.name}</Anchor></Table.Td>
                  <Table.Td>{s.served.map((a) => a.name).join('; ') || '—'}</Table.Td>
                  <Table.Td>{s.served.length}</Table.Td>
                  <Table.Td>{formatDuration(s.rto_min, t)}</Table.Td>
                  <Table.Td>{formatDuration(s.rpo_min, t)}</Table.Td>
                  <Table.Td><BiaChip code={s.criticality} />{s.source === 'manual' ? ` ${t('bcm.manualMark')}` : ''}</Table.Td>
                  <Table.Td>{s.psnc ? t('common.yes') : t('common.no')}</Table.Td>
                  <Table.Td>{s.nis2 ? t('common.yes') : t('common.no')}</Table.Td>
                  <Table.Td>{s.relevance_category ? cat(s.relevance_category) : '—'}</Table.Td>
                  <Table.Td>{cumulative(s.mitigation_level)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
    </Stack>
  )
}

export interface CoherenceItem { code: string; entity?: string; id?: string; label?: string; guaranteed?: number; rto?: number; rpo?: number }

export function CoherenceList({ items }: { items: CoherenceItem[] }) {
  const { t } = useTranslation()
  if (items.length === 0) return <Text size="sm">{t('bcm.coh.none')}</Text>
  const path = (i: CoherenceItem) => (i.entity === 'system' ? `/inventory/systems?open=${i.id}` : i.entity === 'process' ? `/inventory/activities?open=${i.id}` : null)
  return (
    <Stack gap="xs">
      {items.map((i, n) => (
        <Notice key={`${i.code}-${i.id}-${n}`} tone="warn" role="status">
          <Text size="sm">
            {t(`bcm.coh.${i.code}`, { defaultValue: i.code, guaranteed: i.guaranteed !== undefined ? formatDuration(i.guaranteed, t) : '', rto: i.rto !== undefined ? formatDuration(i.rto, t) : '', rpo: i.rpo !== undefined ? formatDuration(i.rpo, t) : '' })}
            {i.label ? <>{': '}{path(i) ? <Anchor component={Link} to={path(i)!} c="inherit" underline="always">{i.label}</Anchor> : i.label}</> : null}
          </Text>
        </Notice>
      ))}
    </Stack>
  )
}

function CampaignCoherence({ campaignId }: { campaignId: string }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['bia-coherence', campaignId], queryFn: () => api<{ results: CoherenceItem[] }>(`/bcm/campaigns/${campaignId}/coherence/`) })
  if (!q.data) return <Loader />
  return <Stack><Text size="sm" c="dimmed" maw={820}>{t('bcm.coh.help')}</Text><CoherenceList items={q.data.results} /></Stack>
}

function AddActivityModal({ campaignId, opened, onClose, onDone }: { campaignId: string; opened: boolean; onClose: () => void; onDone: () => void }) {
  const { t } = useTranslation()
  const [name, setName] = useState('')
  const [parent, setParent] = useState<string | null>(null)
  const [unit, setUnit] = useState<string | null>(null)
  const [kind, setKind] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const acts = useQuery({ queryKey: ['bia-add-activities'], enabled: opened, queryFn: () => api<Page<Entity>>('/inventory/activities/?page_size=200') })
  const orgs = useQuery({ queryKey: ['bia-orgs'], enabled: opened, queryFn: () => api<Page<Entity>>('/inventory/organizations/?page_size=200'), staleTime: 60_000 })
  const add = useMutation({
    mutationFn: () => api(`/bcm/campaigns/${campaignId}/activities/`, { method: 'POST', body: { name, parent, owner_unit: unit, kind } }),
    onSuccess: () => { setName(''); setParent(null); setUnit(null); setKind(null); setError(null); notifications.show({ color: 'green', message: t('bcm.activityAdded') }); onDone() },
    onError: (e) => setError(errorMessage(t, e)),
  })
  return (
    <Modal opened={opened} onClose={onClose} closeButtonProps={{ 'aria-label': t('common.close') }} title={t('bcm.addActivity')} centered>
      <Stack>
        <Text size="sm" c="dimmed">{t('bcm.addActivityHelp')}</Text>
        <TextInput label={t('entity.name')} required value={name} onChange={(e) => setName(e.currentTarget.value)} data-autofocus />
        <Select label={t('bcm.parentLevel')} description={t('bcm.parentHelp')} clearable searchable value={parent} onChange={setParent}
          data={(acts.data?.results ?? []).filter((a) => Number(a.fields.level) < 3).map((a) => ({ value: a.id, label: `${a.code} ${a.name}` }))} />
        <Select label={t('fields.process.owner_unit')} searchable value={unit} onChange={setUnit}
          data={(orgs.data?.results ?? []).filter((o) => (o.custom_fields as Record<string, unknown>)?.kind !== 'supplier').map((o) => ({ value: o.id, label: o.name }))} />
        <Select label={t('fields.process.kind')} clearable value={kind} onChange={setKind} data={['attivita', 'servizio'].map((k) => ({ value: k, label: t(`fieldOptions.process.kind.${k}`) }))} />
        {error && <Text c="red" size="sm" role="alert">{error}</Text>}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>{t('common.cancel')}</Button>
          <Button loading={add.isPending} disabled={!name.trim()} onClick={() => add.mutate()}>{t('bcm.addActivityDo')}</Button>
        </Group>
      </Stack>
    </Modal>
  )
}
