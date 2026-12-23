import { Alert, Button, Drawer, Group, MultiSelect, Paper, Select, Stack, Switch, Text, Textarea, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Entity, type EntityMeta, type Page } from '../../api'
import { useCatalog } from '../../catalogs'
import { formatDuration } from '../../duration'
import { errorMessage } from '../../errors'
import { useLabel, useMeta } from '../../meta'
import { DurationField } from '../DurationField'
import { ConnectionSelect } from '../entity/ConnectionSelect'
import { TransitionBar } from '../entity/TransitionBar'
import { Notice } from '../ui/Notice'
import { BiaChip, useCatalogLabel } from './common'
import { WindowsEditor, type CriticalWindow } from './WindowsEditor'

interface Preview { rto_reference: number | null; proposal: Record<string, string> | null; table: Record<string, string> | null; warnings: string[]; errors: { code: string; band?: string }[]; bands: string[] }
interface MacroArea { macro_area: string; category: string | null }

/** Scheda BIA di un'attività foglia: RTO e fasce critiche, RPO, tabella d'impatto, macro-aree, sistemi di supporto. */
export function BiaRecordEditor({ id, onClose }: { id: string; onClose: () => void }) {
  const { t } = useTranslation()
  const metas = useMeta().data
  const meta = metas?.find((m) => m.key === 'bia_record')
  const q = useQuery({ queryKey: ['entity', 'bia_record', id], queryFn: () => api<Entity>(`/bcm/records/${id}/`) })
  return (
    <Drawer opened onClose={onClose} position="right" size="xl" closeButtonProps={{ 'aria-label': t('common.close') }}
      title={<Title order={4}>{q.data ? `${String((q.data.fields.activity as { name?: string })?.name ?? q.data.name)}` : t('common.loading')}</Title>}>
      {meta && q.data && <Editor key={`${q.data.id}-${q.data.version}`} meta={meta} entity={q.data} />}
    </Drawer>
  )
}

function Editor({ meta, entity }: { meta: EntityMeta; entity: Entity }) {
  const { t } = useTranslation()
  const label = useLabel()
  const qc = useQueryClient()
  const metas = useMeta().data
  const f = entity.fields as Record<string, unknown>
  const status = String(f.status)
  const canEdit = meta.permissions.includes('edit') && status !== 'validated' && !f.superseded
  const bands = useCatalog('unavailability_bands')
  const scale = useCatalog('bia_scale', false)
  const macroCat = useCatalog('nis_macro_areas')
  const catLabel = useCatalogLabel('relevance_categories')
  const regs = useCatalog('specific_regulations')
  const catRels = useCatalog('relevance_categories')
  const orgs = useQuery({ queryKey: ['bia-orgs'], queryFn: () => api<Page<Entity>>('/inventory/organizations/?page_size=200'), staleTime: 60_000 })
  const dir = useQuery({ queryKey: ['directory'], queryFn: () => api<{ id: string; email: string; full_name: string }[]>('/directory/users'), staleTime: 60_000 })

  const [sl, setSl] = useState(f.sl_homogeneous !== false)
  const [rtoSingle, setRtoSingle] = useState<number | null>((f.rto_single as number) ?? null)
  const [rtoOutside, setRtoOutside] = useState<number | null>((f.rto_outside as number) ?? null)
  const [rpo, setRpo] = useState<number | null>((f.rpo as number) ?? null)
  const [windows, setWindows] = useState<CriticalWindow[]>((f.critical_windows as CriticalWindow[]) ?? [])
  const [table, setTable] = useState<Record<string, string>>((f.impact_table as Record<string, string>) ?? {})
  const [tableTouched, setTableTouched] = useState(false)
  const [macros, setMacros] = useState<MacroArea[]>((f.nis_macro_areas as MacroArea[]) ?? [])
  const [regulations, setRegulations] = useState<string[]>((f.specific_regulations as string[]) ?? [])
  const [other, setOther] = useState(String(f.other_dependencies ?? ''))
  const [notes, setNotes] = useState(String(f.notes ?? ''))
  const [unit, setUnit] = useState<string | null>((f.owner_unit as { id: string } | null)?.id ?? null)
  const [owner, setOwner] = useState<string | null>((f.owner as string) ?? null)
  const [systems, setSystems] = useState<string[]>(entity.connections['bia-record-system'] ?? [])
  const [error, setError] = useState<string | null>(null)
  const [preview, setPreview] = useState<Preview | null>(null)

  // anteprima server: RTO di riferimento, proposta e tabella adattata al variare di RTO / fasce
  useEffect(() => {
    const timer = setTimeout(() => {
      api<Preview>(`/bcm/records/${entity.id}/preview/`, { method: 'POST', body: { sl_homogeneous: sl, rto_single: rtoSingle, critical_windows: windows, ...(tableTouched ? { impact_table: table } : {}) } })
        .then((p) => { setPreview(p); if (!tableTouched && p.table) setTable(p.table) }).catch(() => undefined)
    }, 400)
    return () => clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sl, rtoSingle, JSON.stringify(windows), tableTouched, JSON.stringify(table)])

  const save = useMutation({
    mutationFn: () => api<Entity>(`/bcm/records/${entity.id}/`, {
      method: 'PATCH',
      body: {
        version: entity.version,
        fields: { sl_homogeneous: sl, rto_single: sl ? rtoSingle : null, rto_outside: sl ? null : rtoOutside, rpo, critical_windows: sl ? [] : windows, impact_table: table, nis_macro_areas: macros, specific_regulations: regulations, other_dependencies: other, notes, owner_unit: unit, owner },
        connections: { 'bia-record-system': systems },
      },
    }),
    onSuccess: () => { setError(null); void qc.invalidateQueries({ queryKey: ['entity', 'bia_record'] }); void qc.invalidateQueries({ queryKey: ['bia-records'] }); void qc.invalidateQueries({ queryKey: ['bia-overview'] }); notifications.show({ color: 'green', message: t('entity.saved') }) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const suggest = useMutation({
    mutationFn: () => api<{ results: { id: string }[] }>(`/bcm/records/${entity.id}/system-suggestions/`),
    onSuccess: (r) => setSystems((s) => [...new Set([...s, ...r.results.map((x) => x.id)])]),
  })

  const order = (scale.data?.items ?? []).map((i) => i.code)
  const bandItems = bands.data?.items ?? []
  const proposal = preview?.proposal ?? (f.impact_table_proposed as Record<string, string>) ?? {}
  const kIndex = bandItems.findIndex((b) => proposal[b.code] === order[order.length - 1]) // dalla fascia dell'RTO in poi: sempre Alto
  const locked = (code: string) => kIndex >= 0 && bandItems.findIndex((b) => b.code === code) >= kIndex
  const sysMeta = metas?.find((m) => m.key === 'system')
  const sysConn = meta.connections.find((c) => c.key === 'bia-record-system')
  const errorsByBand = new Map((preview?.errors ?? []).filter((e) => e.band).map((e) => [e.band as string, e.code]))
  const setMacro = (codes: string[]) => setMacros(codes.map((c) => macros.find((m) => m.macro_area === c) ?? { macro_area: c, category: null }))

  return (
    <Stack gap="md">
      <Group gap="sm">
        <Text size="sm" c="dimmed">{t('bcm.recordHelp')}</Text>
      </Group>
      {!!f.superseded && <Notice tone="info" role="status"><Text size="sm">{t('bcm.superseded')}</Text></Notice>}
      <TransitionBar meta={meta} id={entity.id} onChanged={() => { void qc.invalidateQueries({ queryKey: ['entity', 'bia_record'] }); void qc.invalidateQueries({ queryKey: ['bia-records'] }); void qc.invalidateQueries({ queryKey: ['bia-overview'] }) }} />
      <Paper withBorder p="md" radius="md">
        <Stack gap="sm">
          <Title order={5}>{t('bcm.responsible')}</Title>
          <Group align="flex-start" grow>
            <Select label={t('fields.bia_record.owner_unit')} required searchable disabled={!canEdit} value={unit} onChange={setUnit}
              data={(orgs.data?.results ?? []).filter((o) => (o.custom_fields as Record<string, unknown>)?.kind !== 'supplier').map((o) => ({ value: o.id, label: o.name }))} />
            <Select label={t('fields.bia_record.owner')} searchable clearable disabled={!canEdit} value={owner} onChange={setOwner}
              data={(dir.data ?? []).map((u) => ({ value: u.id, label: u.full_name === u.email ? u.email : `${u.full_name} (${u.email})` }))} />
          </Group>
        </Stack>
      </Paper>
      <Paper withBorder p="md" radius="md">
        <Stack gap="sm">
          <Title order={5}>{t('bcm.timesTitle')}</Title>
          <Switch label={t('bcm.slHomogeneous')} disabled={!canEdit} checked={sl} onChange={(e) => setSl(e.currentTarget.checked)} />
          {sl ? (
            <DurationField label={t('bcm.rtoSingle')} required disabled={!canEdit} value={rtoSingle} onChange={setRtoSingle} />
          ) : (
            <>
              <WindowsEditor value={windows} onChange={setWindows} disabled={!canEdit} />
              <DurationField label={t('bcm.rtoOutside')} description={t('bcm.rtoOutsideHelp')} required disabled={!canEdit} value={rtoOutside} onChange={setRtoOutside} />
            </>
          )}
          <DurationField label={t('bcm.rpo')} description={t('bcm.rpoHelp')} required disabled={!canEdit} value={rpo} onChange={setRpo} />
          <Text size="sm">{t('bcm.rtoReference')}: <b>{preview ? (preview.rto_reference === null ? '—' : <DurationText m={preview.rto_reference} />) : <DurationText m={f.rto_reference as number | null} />}</b></Text>
        </Stack>
      </Paper>
      <Paper withBorder p="md" radius="md">
        <Stack gap="xs">
          <Title order={5}>{t('bcm.impactTitle')}</Title>
          <Text size="xs" c="dimmed">{t('bcm.impactHelp')}</Text>
          {(preview?.warnings?.length ?? 0) > 0 && <Notice tone="warn" role="status"><Text size="sm">{t('bcm.impactWarnings', { bands: preview!.warnings.join(', ') })}</Text></Notice>}
          {preview?.rto_reference == null && <Text size="sm" c="dimmed">{t('bcm.impactNeedsRto')}</Text>}
          {preview?.rto_reference != null && bandItems.map((b) => {
            const isLocked = locked(b.code)
            const minIdx = Math.max(0, order.indexOf(proposal[b.code]))
            const maxIdx = isLocked ? order.length - 1 : order.length - 2
            const options = order.slice(minIdx, maxIdx + 1).map((c) => ({ value: c, label: scale.data?.items.find((i) => i.code === c) ? label(scale.data.items.find((i) => i.code === c)!.labels, c) : c }))
            const err = errorsByBand.get(b.code)
            return (
              <Group key={b.code} align="flex-end" wrap="nowrap">
                <Text size="sm" w={150}>{label(b.labels, b.code)}</Text>
                <Select aria-label={`${t('bcm.impact')} — ${label(b.labels, b.code)}`} w={220} allowDeselect={false} data={options} disabled={!canEdit || isLocked}
                  value={table[b.code] ?? null} error={err ? t(`bcm.impactError.${err}`) : undefined}
                  onChange={(v) => { if (!v) return; setTableTouched(true); setTable(raiseFollowing(table, b.code, v, bandItems.map((x) => x.code), order)) }} />
                <Text size="xs" c="dimmed">{isLocked ? t('bcm.impactLocked') : `${t('bcm.proposal')}: `}{!isLocked && <BiaChip code={proposal[b.code]} />}</Text>
              </Group>
            )
          })}
        </Stack>
      </Paper>
      <Paper withBorder p="md" radius="md">
        <Stack gap="sm">
          <Title order={5}>{t('bcm.nisTitle')}</Title>
          {(macroCat.data?.items.length ?? 0) === 0 && <Notice tone="warn" role="status"><Text size="sm">{t('bcm.macroCatalogEmpty')}</Text></Notice>}
          <MultiSelect label={t('bcm.macroAreas')} searchable clearable disabled={!canEdit} value={macros.map((m) => m.macro_area)} onChange={setMacro}
            data={(macroCat.data?.items ?? []).map((i) => ({ value: i.code, label: label(i.labels, i.code) }))} />
          {macros.map((m) => {
            const item = macroCat.data?.items.find((i) => i.code === m.macro_area)
            const def = (item?.data.relevance_category as string) ?? null
            return (
              <Select key={m.macro_area} label={t('bcm.categoryFor', { name: item ? label(item.labels, m.macro_area) : m.macro_area })} description={def ? t('bcm.categoryDefault', { name: catLabel(def) }) : undefined}
                clearable disabled={!canEdit} value={m.category} onChange={(v) => setMacros(macros.map((x) => (x.macro_area === m.macro_area ? { ...x, category: v } : x)))}
                data={(relevanceOptions())} />
            )
          })}
          <MultiSelect label={t('bcm.regulations')} searchable clearable disabled={!canEdit} value={regulations} onChange={setRegulations}
            data={(regs.data?.items ?? []).map((i) => ({ value: i.code, label: label(i.labels, i.code) }))} />
        </Stack>
      </Paper>
      <Paper withBorder p="md" radius="md">
        <Stack gap="sm">
          <Title order={5}>{t('bcm.supportTitle')}</Title>
          {sysConn && <ConnectionSelect conn={sysConn} target={sysMeta} value={systems} onChange={setSystems} disabled={!canEdit} />}
          {canEdit && <Group><Button size="xs" variant="default" loading={suggest.isPending} onClick={() => suggest.mutate()}>{t('bcm.suggestSystems')}</Button></Group>}
          <Textarea label={t('fields.bia_record.other_dependencies')} description={t('bcm.otherHelp')} disabled={!canEdit} autosize minRows={2} value={other} onChange={(e) => setOther(e.currentTarget.value)} />
          <Textarea label={t('fields.bia_record.notes')} disabled={!canEdit} autosize minRows={2} value={notes} onChange={(e) => setNotes(e.currentTarget.value)} />
        </Stack>
      </Paper>
      {error && <Alert color="red" role="alert"><Text size="sm">{error}</Text></Alert>}
      {canEdit && <Group justify="flex-end"><Button loading={save.isPending} onClick={() => save.mutate()}>{t('common.save')}</Button></Group>}
    </Stack>
  )

  function relevanceOptions() {
    return (catRels.data?.items ?? []).map((i) => ({ value: i.code, label: label(i.labels, i.code) }))
  }
}

function DurationText({ m }: { m: number | null | undefined }) {
  const { t } = useTranslation()
  return <>{formatDuration(m ?? null, t)}</>
}

/** Alzare una fascia alza anche le successive fino a quel livello (la tabella non decresce mai). */
function raiseFollowing(table: Record<string, string>, band: string, level: string, bandOrder: string[], scale: string[]) {
  const out = { ...table, [band]: level }
  for (const b of bandOrder.slice(bandOrder.indexOf(band) + 1)) {
    if (scale.indexOf(out[b]) < scale.indexOf(level)) out[b] = level
  }
  return out
}
