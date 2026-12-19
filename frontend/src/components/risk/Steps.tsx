import { ActionIcon, Anchor, Badge, Button, Checkbox, Group, Loader, SegmentedControl, Stack, Table, Text, Tooltip } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconArrowBackUp } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { api, type Entity, type Page } from '../../api'
import { useCatalog } from '../../catalogs'
import { errorMessage } from '../../errors'
import { useLabel } from '../../meta'
import { EntityDrawer } from '../entity/EntityDrawer'
import { EntityPage } from '../entity/EntityPage'
import { EmptyState } from '../ui/EmptyState'
import { StatusChip } from '../ui/StatusChip'
import { BandChip, useEntityMeta } from './shared'

function useOpen() {
  const [params, setParams] = useSearchParams()
  const open = params.get('open')
  const set = (v: string | null) => setParams((p) => { const n = new URLSearchParams(p); if (v) n.set('open', v); else n.delete('open'); return n }, { replace: !v })
  return [open, set] as const
}

function usePost(path: string, okKey: string, onDone: () => void) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body?: Record<string, unknown>) => api<Record<string, number>>(path, { method: 'POST', body: body ?? {} }),
    onSuccess: (r) => {
      void qc.invalidateQueries()
      notifications.show({ color: 'green', message: t(okKey, r) })
      onDone()
    },
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })
}

// --- passi 1 e 2: sistemi e input -----------------------------------------------------------------------------------------
export function SystemsStep({ campaignId, running, onChanged, mode }: { campaignId: string; running: boolean; onChanged: () => void; mode: 'systems' | 'inputs' }) {
  const { t } = useTranslation()
  const meta = useEntityMeta('campaign_system')
  const refresh = usePost(`/risk/campaigns/${campaignId}/refresh-systems/`, 'risk.refreshed', onChanged)
  const sync = usePost(`/risk/campaigns/${campaignId}/sync/`, 'risk.synced', onChanged)
  if (!meta) return <Loader />
  return (
    <Stack>
      {running && (
        <Group gap="sm">
          <Button variant="default" loading={refresh.isPending} onClick={() => refresh.mutate()}>{t('risk.reacquireAll')}</Button>
          {mode === 'inputs' && <Button variant="default" loading={refresh.isPending} onClick={() => refresh.mutate({ factors: true })}>{t('risk.reacquireWithFactors')}</Button>}
          <Button variant="default" loading={sync.isPending} onClick={() => sync.mutate()}>{t('risk.syncGroups')}</Button>
        </Group>
      )}
      <EntityPage meta={meta} embedded extraQuery={`&f.campaign=${campaignId}`} />
    </Stack>
  )
}

// --- passo 3: fattori di contesto ------------------------------------------------------------------------------------------------
export function FactorsStep({ campaignId, running, onChanged }: { campaignId: string; running: boolean; onChanged: () => void }) {
  const { t } = useTranslation()
  const label = useLabel()
  const qc = useQueryClient()
  const factors = useCatalog('context_factors')
  const groups = useCatalog('homogeneous_groups', false)
  const systemMeta = useEntityMeta('system')
  const q = useQuery({ queryKey: ['entities', 'campaign_system', 'factors', campaignId], queryFn: () => api<Page<Entity>>(`/risk/campaign-systems/?page_size=200&f.campaign=${campaignId}&f.included=true`) })
  const save = useMutation({
    mutationFn: (p: { id: string; list: string[] }) => api(`/risk/campaign-systems/${p.id}/`, { method: 'PATCH', body: { fields: { context_factors: p.list } } }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['entities'] }); void qc.invalidateQueries({ queryKey: ['entity'] }); onChanged() },
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })
  const push = usePost('/risk/campaign-systems/_/push-factors/', 'risk.pushed', () => undefined)
  const pushOne = useMutation({
    mutationFn: (id: string) => api(`/risk/campaign-systems/${id}/push-factors/`, { method: 'POST', body: {} }),
    onSuccess: () => notifications.show({ color: 'green', message: t('risk.pushed') }),
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })
  void push
  if (q.isLoading || !factors.data) return <Loader />
  const rows = q.data?.results ?? []
  if (rows.length === 0) return <EmptyState title={t('risk.noSystemsTitle')} text={t('risk.noSystemsText')} />
  const gl = (c: unknown) => label(groups.data?.items.find((i) => i.code === c)?.labels, String(c ?? '—'))
  return (
    <Table.ScrollContainer minWidth={700} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
      <Table verticalSpacing="xs" highlightOnHover>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>{t('entities.system')}</Table.Th>
            {factors.data.items.map((f) => <Table.Th key={f.code} ta="center">{label(f.labels, f.code)}</Table.Th>)}
            <Table.Th>{t('fields.campaign_system.group')}</Table.Th>
            <Table.Th />
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {rows.map((s) => {
            const cur = (s.fields.context_factors as string[]) ?? []
            return (
              <Table.Tr key={s.id}>
                <Table.Td fw={500}>{s.name}</Table.Td>
                {factors.data!.items.map((f) => (
                  <Table.Td key={f.code} ta="center">
                    <Checkbox style={{ display: 'inline-flex' }} disabled={!running} checked={cur.includes(f.code)} aria-label={`${s.name} — ${label(f.labels, f.code)}`}
                      onChange={(e) => save.mutate({ id: s.id, list: e.currentTarget.checked ? [...cur, f.code] : cur.filter((x) => x !== f.code) })} />
                  </Table.Td>
                ))}
                <Table.Td>
                  <Text size="sm">{gl(s.fields.group)}</Text>
                  {s.fields.group !== s.fields.group_proposed && <Text size="xs" c="dimmed">{t('risk.proposedGroup', { group: gl(s.fields.group_proposed) })}</Text>}
                </Table.Td>
                <Table.Td>
                  {running && systemMeta?.permissions.includes('edit') && (
                    <Tooltip label={t('risk.pushFactors')}>
                      <ActionIcon variant="subtle" aria-label={`${t('risk.pushFactors')}: ${s.name}`} onClick={() => pushOne.mutate(s.id)}><IconArrowBackUp size={16} /></ActionIcon>
                    </Tooltip>
                  )}
                </Table.Td>
              </Table.Tr>
            )
          })}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  )
}

// --- passo 4: gruppi omogenei ------------------------------------------------------------------------------------------------------
export function GroupsStep({ campaignId }: { campaignId: string }) {
  const { t } = useTranslation()
  const label = useLabel()
  const [open, setOpen] = useOpen()
  const meta = useEntityMeta('campaign_group')
  const bia = useCatalog('bia_scale', false)
  const groups = useQuery({ queryKey: ['entities', 'campaign_group', 'step', campaignId], queryFn: () => api<Page<Entity>>(`/risk/campaign-groups/?page_size=50&f.campaign=${campaignId}`) })
  const systems = useQuery({ queryKey: ['entities', 'campaign_system', 'step', campaignId], queryFn: () => api<Page<Entity>>(`/risk/campaign-systems/?page_size=200&f.campaign=${campaignId}&f.included=true`) })
  if (!meta || groups.isLoading) return <Loader />
  const rows = (groups.data?.results ?? []).sort((a, b) => String(a.fields.group).localeCompare(String(b.fields.group)))
  if (rows.length === 0) return <EmptyState title={t('risk.noGroupsTitle')} text={t('risk.noGroupsText')} />
  const crit = (c: unknown) => label(bia.data?.items.find((i) => i.code === c)?.labels, String(c ?? '—'))
  return (
    <>
      <Table.ScrollContainer minWidth={720} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
        <Table verticalSpacing="xs" highlightOnHover>
          <Table.Thead><Table.Tr>
            <Table.Th>{t('fields.campaign_group.group')}</Table.Th><Table.Th>{t('risk.groupSystems')}</Table.Th><Table.Th>{t('fields.campaign_group.characterizing_factors')}</Table.Th>
            <Table.Th>{t('fields.campaign_group.reference_criticality')}</Table.Th><Table.Th>{t('fields.campaign_group.contains_ict_asset')}</Table.Th>
          </Table.Tr></Table.Thead>
          <Table.Tbody>
            {rows.map((g) => (
              <Table.Tr key={g.id} style={{ cursor: 'pointer' }} onClick={() => setOpen(g.id)}>
                <Table.Td fw={600}>{g.name}</Table.Td>
                <Table.Td>{(systems.data?.results ?? []).filter((s) => s.fields.group === g.fields.group).map((s) => <Badge key={s.id} variant="light" mr={4} mb={4}>{s.name}</Badge>)}</Table.Td>
                <Table.Td>{String(g.fields.characterizing_factors || '—')}</Table.Td>
                <Table.Td>{crit(g.fields.reference_criticality)}</Table.Td>
                <Table.Td>{g.fields.contains_ict_asset ? '✓' : '—'}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {open && <EntityDrawer key={open} meta={meta} id={open} onClose={() => setOpen(null)} />}
    </>
  )
}

// --- passo 5: identificazione (applicabilità) --------------------------------------------------------------------------------------------
interface Matrix { groups: { code: string; name: string }[]; rows: { scenario: string; code: string; name: string; scope: string; cells: Record<string, { id: string; applicability: string; proposed: string; status: string }> }[] }

export function IdentifyStep({ campaignId, running, onChanged }: { campaignId: string; running: boolean; onChanged: () => void }) {
  const { t } = useTranslation()
  const [open, setOpen] = useOpen()
  const meta = useEntityMeta('risk_assessment')
  const gen = usePost(`/risk/campaigns/${campaignId}/generate-assessments/`, 'risk.generated', onChanged)
  const q = useQuery({ queryKey: ['matrix', campaignId], queryFn: () => api<Matrix>(`/risk/campaigns/${campaignId}/matrix/`) })
  if (!meta || q.isLoading) return <Loader />
  const m = q.data!
  const cols = [...m.groups.map((g) => g.code), 'GME']
  return (
    <Stack>
      {running && <Group><Button loading={gen.isPending} onClick={() => gen.mutate()}>{t('risk.generate')}</Button></Group>}
      {m.rows.length === 0 ? <EmptyState title={t('risk.noAssessmentsTitle')} text={t('risk.noAssessmentsText')} /> : (
        <Table.ScrollContainer minWidth={640} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
          <Table verticalSpacing={4} highlightOnHover>
            <Table.Thead><Table.Tr><Table.Th>{t('risk.scenario')}</Table.Th>{cols.map((c) => <Table.Th key={c} ta="center">{c}</Table.Th>)}</Table.Tr></Table.Thead>
            <Table.Tbody>
              {m.rows.map((r) => (
                <Table.Tr key={r.scenario}>
                  <Table.Td><Text span fw={600} size="sm" mr={6}>{r.code}</Text><Text span size="sm">{r.name}</Text></Table.Td>
                  {cols.map((c) => {
                    const cell = r.cells[c]
                    return (
                      <Table.Td key={c} ta="center">
                        {cell ? (
                          <Anchor component="button" type="button" onClick={() => setOpen(cell.id)} aria-label={`${r.code} ${c}: ${t(`risk.applicability.${cell.applicability}`)}`}>
                            <StatusChip tone={cell.applicability === 'applicable' ? 'info' : 'neutral'} size="sm">{t(`risk.applicability.${cell.applicability}`)}</StatusChip>
                          </Anchor>
                        ) : '—'}
                      </Table.Td>
                    )
                  })}
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      {open && <EntityDrawer key={open} meta={meta} id={open} onClose={() => { setOpen(null); void q.refetch() }} />}
    </Stack>
  )
}

// --- passo 6: analisi e ponderazione -------------------------------------------------------------------------------------------------------
interface Registry {
  scales: { probability: { code: string; value: number }[]; impact: { code: string; value: number }[]; bands: { code: string; min: number; max: number; tone: string }[]; threshold: number }
  inherent: Cell[]; current: Cell[]; expected: Cell[]; by_group: Record<string, Record<string, number>>
}
interface Cell { probability: string; impact: string; count: number }

export function AnalysisStep({ campaignId }: { campaignId: string }) {
  const { t } = useTranslation()
  const [view, setView] = useState('registry')
  const meta = useEntityMeta('risk_assessment')
  if (!meta) return <Loader />
  return (
    <Stack>
      <SegmentedControl aria-label={t('tasks.view')} value={view} onChange={setView} w="fit-content"
        data={[{ value: 'registry', label: t('risk.registry') }, { value: 'heatmap', label: t('risk.heatmap') }]} />
      {view === 'registry' ? <EntityPage meta={meta} embedded extraQuery={`&f.campaign=${campaignId}`} /> : <Heatmaps campaignId={campaignId} />}
    </Stack>
  )
}

function Heatmaps({ campaignId }: { campaignId: string }) {
  const { t } = useTranslation()
  const label = useLabel()
  const prob = useCatalog('probability_scale', false)
  const imp = useCatalog('impact_scale', false)
  const q = useQuery({ queryKey: ['registry', campaignId], queryFn: () => api<Registry>(`/risk/campaigns/${campaignId}/registry/`) })
  if (q.isLoading || !prob.data || !imp.data) return <Loader />
  const r = q.data!
  const toneOf = (score: number) => r.scales.bands.find((b) => score >= b.min && score <= b.max)?.tone ?? 'neutral'
  const P = [...r.scales.probability].sort((a, b) => a.value - b.value)
  const I = [...r.scales.impact].sort((a, b) => b.value - a.value)
  const lab = (items: typeof prob.data.items, code: string) => label(items.find((i) => i.code === code)?.labels, code)
  const Matrix = ({ title, cells }: { title: string; cells: Cell[] }) => (
    <Stack gap={4}>
      <Text fw={600} size="sm">{title}</Text>
      <table className="grace-heat">
        <caption className="grace-sr">{title}</caption>
        <thead>
          <tr>
            <td />
            {P.map((p) => <th key={p.code} scope="col"><Text size="xs" c="dimmed" ta="center">{lab(prob.data!.items, p.code)}</Text></th>)}
          </tr>
        </thead>
        <tbody>
          {I.map((i) => (
            <tr key={i.code}>
              <th scope="row"><Text size="xs" c="dimmed" ta="right" pr={4}>{lab(imp.data!.items, i.code)}</Text></th>
              {P.map((p) => {
                const score = p.value * i.value
                const n = cells.find((c) => c.probability === p.code && c.impact === i.code)?.count ?? 0
                return (
                  <td key={p.code}>
                    <div className="grace-matrix-cell" data-tone={toneOf(score)} title={`${lab(prob.data!.items, p.code)} × ${lab(imp.data!.items, i.code)} = ${score}`}>
                      <span>{score}</span>{n > 0 && <strong aria-label={t('risk.countRisks', { count: n })}>{n}</strong>}
                    </div>
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </Stack>
  )
  return (
    <Stack>
      <Text size="sm" c="dimmed">{t('risk.heatHelp', { threshold: r.scales.threshold })}</Text>
      <Group align="flex-start" gap="xl" wrap="wrap">
        <Matrix title={t('risk.inherent')} cells={r.inherent} />
        <Matrix title={t('risk.currentResidual')} cells={r.current} />
        <Matrix title={t('risk.expectedResidual')} cells={r.expected} />
      </Group>
      <Text fw={600} size="sm">{t('risk.byGroup')}</Text>
      <Table verticalSpacing={4} w="fit-content">
        <Table.Thead><Table.Tr><Table.Th>{t('fields.campaign_group.group')}</Table.Th>{r.scales.bands.map((b) => <Table.Th key={b.code}><BandChip band={b.code} /></Table.Th>)}</Table.Tr></Table.Thead>
        <Table.Tbody>
          {Object.entries(r.by_group).sort().map(([g, counts]) => (
            <Table.Tr key={g}><Table.Td fw={600}>{g}</Table.Td>{r.scales.bands.map((b) => <Table.Td key={b.code} ta="center">{counts[b.code] ?? 0}</Table.Td>)}</Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Stack>
  )
}
