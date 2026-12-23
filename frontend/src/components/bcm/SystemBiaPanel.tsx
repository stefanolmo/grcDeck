import { Button, Checkbox, Group, Paper, Stack, Table, Text, TextInput, Textarea, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { api, type Entity, type EntityMeta } from '../../api'
import { useCatalog } from '../../catalogs'
import { formatDuration } from '../../duration'
import { errorMessage } from '../../errors'
import { useLabel } from '../../meta'
import { DateField } from '../DateField'
import { Notice } from '../ui/Notice'
import { StatusChip } from '../ui/StatusChip'
import { BiaChip, Row, useCatalogLabel } from './common'

interface Detail { rto_min: number; determined_by: { id: string; code: string; name: string }; base: string; plus_activities: boolean; plus_regulations: boolean; final: string; served: number; campaign?: { code?: string } | null }
interface Bia {
  official: { criticality: string | null; source: string | null; detail: Detail | null }
  preview: Detail | null
  served: { id: string; code: string; name: string; rto_reference: number | null; has_regulations: boolean }[]
  qualifications: { gaps: Record<string, string>; undeclared: string[] }
  relevance: { category: string | null; detail: { determined_by: { activity: string; macro_area: string; category: string }[] } | null }
  mitigation: { min: string | null; applied: string | null; levels: string[] }
}
interface QDetail { criteria: string[]; rationale: string; ict_asset_model_ref: string; ict_asset_model_date: string }

/** «Come è calcolata» la criticità del sistema + qualificazioni regolamentari, rilevanza e livello di mitigazione. */
export function SystemBiaPanel({ meta, entity }: { meta: EntityMeta; entity: Entity }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['system-bia', entity.id, entity.version], queryFn: () => api<Bia>(`/bcm/systems/${entity.id}/bia/`) })
  const catLabel = useCatalogLabel('relevance_categories')
  const macroLabel = useCatalogLabel('nis_macro_areas')
  const d = q.data
  const sourceTone = d?.official.source === 'bia' ? 'ok' : d?.official.source === 'manual' ? 'warn' : 'neutral'
  const det = d?.official.detail
  const canEdit = meta.permissions.includes('edit')
  return (
    <Stack gap="md">
      <Paper withBorder p="md" radius="md">
        <Title order={5} mb="xs">{t('bcm.critTitle')}</Title>
        <Row label={t('bcm.critValue')}><BiaChip code={d?.official.criticality} size="md" /></Row>
        <Row label={t('bcm.critSource')}>
          {d?.official.source ? <StatusChip tone={sourceTone} size="sm">{t(`bcm.source.${d.official.source}`)}</StatusChip> : '—'}
        </Row>
        {d?.official.source === 'computed' && <Notice tone="warn" role="status"><Text size="sm">{t('bcm.provisionalRule')}</Text></Notice>}
        {d?.official.source === 'manual' && <Notice tone="warn" role="status"><Text size="sm">{t('bcm.manualWarning')}</Text></Notice>}
        {det && (
          <Stack gap={2} mt="sm">
            <Text fw={600} size="sm">{t('bcm.howComputed')}</Text>
            <Text size="sm">{t('bcm.step1', { rto: formatDuration(det.rto_min, t), activity: `${det.determined_by.code} ${det.determined_by.name}` })}</Text>
            <Text size="sm">{t('bcm.step2')} <BiaChip code={det.base} /></Text>
            <Text size="sm">{det.plus_activities ? t('bcm.step3yes', { count: det.served }) : t('bcm.step3no')}</Text>
            <Text size="sm">{det.plus_regulations ? t('bcm.step4yes') : t('bcm.step4no')}</Text>
            <Text size="sm">{t('bcm.step5')} <BiaChip code={det.final} /></Text>
            {det.campaign?.code && <Text size="xs" c="dimmed">{t('bcm.valuesFrom', { code: det.campaign.code })}</Text>}
          </Stack>
        )}
        {d?.preview && d.preview.final !== d.official.criticality && (
          <Notice tone="info" role="status"><Text size="sm">{t('bcm.previewDiffers')} <BiaChip code={d.preview.final} /></Text></Notice>
        )}
      </Paper>

      <Paper withBorder p="md" radius="md">
        <Title order={5} mb="xs">{t('bcm.servedTitle')}</Title>
        {d && d.served.length === 0 && <Text size="sm" c="dimmed">{t('bcm.noServed')}</Text>}
        {d && d.served.length > 0 && (
          <Table verticalSpacing="xs">
            <Table.Thead><Table.Tr><Table.Th>{t('bcm.activity')}</Table.Th><Table.Th>{t('bcm.rtoReference')}</Table.Th><Table.Th>{t('bcm.regulations')}</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {d.served.map((a) => (
                <Table.Tr key={a.id}>
                  <Table.Td><Link to={`/inventory/activities?open=${a.id}`}>{a.code} {a.name}</Link></Table.Td>
                  <Table.Td>{formatDuration(a.rto_reference, t)}</Table.Td>
                  <Table.Td>{a.has_regulations ? t('common.yes') : t('common.no')}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
      </Paper>

      <QualificationsEditor meta={meta} entity={entity} canEdit={canEdit} undeclared={d?.qualifications.undeclared ?? []} />

      <Paper withBorder p="md" radius="md">
        <Title order={5} mb="xs">{t('bcm.mitigationTitle')}</Title>
        <Row label={t('bcm.relevance')}>{d?.relevance.category ? <StatusChip tone="info" size="sm">{catLabel(d.relevance.category)}</StatusChip> : '—'}</Row>
        {d?.relevance.detail?.determined_by?.length ? (
          <Row label={t('bcm.determinedBy')}>{d.relevance.detail.determined_by.map((x) => `${x.activity} · ${macroLabel(x.macro_area)}`).join('; ')}</Row>
        ) : null}
        <Row label={t('bcm.levelMin')}>{d?.mitigation.min ?? '—'}</Row>
        <Row label={t('bcm.levelApplied')}>{d?.mitigation.applied ? `${d.mitigation.applied} (${d.mitigation.levels.join(' + ')})` : '—'}</Row>
        <Text size="xs" c="dimmed" mt="xs">{t('bcm.levelHelp')}</Text>
        {d && !d.relevance.category && <Text size="sm" c="dimmed" mt="xs">{t('bcm.noRelevance')}</Text>}
        <Group mt="sm"><Button component={Link} to="/compliance/requirements?view=mitigation" variant="default" size="xs">{t('bcm.openMatrix')}</Button></Group>
      </Paper>
    </Stack>
  )
}

function QualificationsEditor({ meta, entity, canEdit, undeclared }: { meta: EntityMeta; entity: Entity; canEdit: boolean; undeclared: string[] }) {
  const { t } = useTranslation()
  const label = useLabel()
  const qc = useQueryClient()
  const quals = (entity.fields.regulatory_qualifications ?? []) as string[]
  const qcat = useCatalog('regulatory_qualifications')
  const criteria = useCatalog('regulatory_qualification_criteria')
  const [vals, setVals] = useState<Record<string, QDetail>>(() => {
    const src = (entity.fields.qualification_details ?? {}) as Record<string, Partial<QDetail>>
    return Object.fromEntries(quals.map((c) => [c, { criteria: src[c]?.criteria ?? [], rationale: src[c]?.rationale ?? '', ict_asset_model_ref: src[c]?.ict_asset_model_ref ?? '', ict_asset_model_date: src[c]?.ict_asset_model_date ?? '' }]))
  })
  const [error, setError] = useState<string | null>(null)
  const save = useMutation({
    mutationFn: () => api<Entity>(`${meta.path}/${entity.id}/`, { method: 'PATCH', body: { fields: { qualification_details: vals }, version: entity.version } }),
    onSuccess: () => {
      setError(null)
      void qc.invalidateQueries({ queryKey: ['entity', meta.key] }); void qc.invalidateQueries({ queryKey: ['entities', meta.key] }); void qc.invalidateQueries({ queryKey: ['system-bia'] })
      notifications.show({ color: 'green', message: t('entity.saved') })
    },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const set = (code: string, patch: Partial<QDetail>) => setVals((v) => ({ ...v, [code]: { ...v[code], ...patch } }))
  return (
    <Paper withBorder p="md" radius="md">
      <Title order={5} mb="xs">{t('bcm.qualTitle')}</Title>
      <Text size="xs" c="dimmed" mb="sm">{t('bcm.qualHelp')}</Text>
      {quals.length === 0 && <Text size="sm" c="dimmed">{t('bcm.noQualifications')}</Text>}
      <Stack gap="md">
        {quals.map((code) => {
          const item = qcat.data?.items.find((i) => i.code === code)
          const list = (criteria.data?.items ?? []).filter((c) => c.data.qualification === code)
          const rule = (item?.data.rule as string) ?? 'all'
          const v = vals[code] ?? { criteria: [], rationale: '', ict_asset_model_ref: '', ict_asset_model_date: '' }
          return (
            <Stack key={code} gap="xs">
              <Group gap="xs">
                <Text fw={600} size="sm">{item ? label(item.labels, code) : code}</Text>
                {undeclared.includes(code) && <StatusChip tone="warn" size="sm">{t('bcm.undeclared')}</StatusChip>}
              </Group>
              {list.length > 0 && <Text size="xs" c="dimmed">{t(`bcm.rule.${rule}`)}</Text>}
              {list.map((c) => (
                <Checkbox key={c.code} disabled={!canEdit} label={label(c.labels, c.code)} checked={v.criteria.includes(c.code)}
                  onChange={(e) => set(code, { criteria: e.currentTarget.checked ? [...v.criteria, c.code] : v.criteria.filter((x) => x !== c.code) })} />
              ))}
              <Textarea label={t('bcm.qualRationale')} disabled={!canEdit} autosize minRows={2} value={v.rationale} onChange={(e) => set(code, { rationale: e.currentTarget.value })} />
              {item?.data.asset_model ? (
                <Group align="flex-start" grow>
                  <TextInput label={t('bcm.ictRef')} description={t('bcm.ictRefHelp')} disabled={!canEdit} value={v.ict_asset_model_ref} onChange={(e) => set(code, { ict_asset_model_ref: e.currentTarget.value })} />
                  <DateField label={t('bcm.ictDate')} disabled={!canEdit} value={v.ict_asset_model_date || null} onChange={(x) => set(code, { ict_asset_model_date: (x as string) ?? '' })} />
                </Group>
              ) : null}
            </Stack>
          )
        })}
      </Stack>
      {error && <Text c="red" size="sm" mt="sm" role="alert">{error}</Text>}
      {canEdit && quals.length > 0 && <Group mt="md"><Button loading={save.isPending} onClick={() => save.mutate()}>{t('common.save')}</Button></Group>}
    </Paper>
  )
}

