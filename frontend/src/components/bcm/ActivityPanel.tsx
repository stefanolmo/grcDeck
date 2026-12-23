import { Paper, Stack, Table, Text, Title } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import type { Entity, EntityMeta } from '../../api'
import { useCatalog } from '../../catalogs'
import { formatDuration } from '../../duration'
import { useLabel } from '../../meta'
import { Notice } from '../ui/Notice'
import { StatusChip } from '../ui/StatusChip'
import { BiaChip, Row, useCatalogLabel } from './common'

interface Window { label?: string; weekdays?: number[]; time_from?: string; time_to?: string; date_from?: string; date_to?: string; rto?: number; rto_rationale?: string }
interface MacroArea { macro_area: string; category?: string | null }

/** Scheda «BIA» di un'attività o servizio: valori dell'ultima campagna chiusa (sola lettura) o valori provvisori. */
export function ActivityPanel({ entity }: { meta: EntityMeta; entity: Entity }) {
  const { t } = useTranslation()
  const label = useLabel()
  const f = entity.fields as Record<string, unknown>
  const bands = useCatalog('unavailability_bands')
  const macroLabel = useCatalogLabel('nis_macro_areas')
  const regLabel = useCatalogLabel('specific_regulations')
  const catLabel = useCatalogLabel('relevance_categories')
  const source = (f.bia_source ?? {}) as { code?: string; closed_at?: string }
  const isLeaf = f.is_leaf !== false
  const rto = f.rto_reference as number | null
  const windows = (f.critical_windows ?? []) as Window[]
  const table = (f.impact_table ?? {}) as Record<string, string>
  const macros = (f.nis_macro_areas ?? []) as MacroArea[]
  const regs = (f.specific_regulations ?? []) as string[]
  const dayName = (d: number) => t(`bcm.weekday.${d}`)
  return (
    <Stack gap="md">
      {source.code
        ? <Notice tone="info" role="status"><Text size="sm">{t('bcm.valuesFrom', { code: source.code })}</Text></Notice>
        : <Notice tone="warn" role="status"><Text size="sm">{t('bcm.provisional')}</Text></Notice>}
      {!isLeaf && <Notice tone="info" role="status"><Text size="sm">{t('bcm.aggregated')}</Text></Notice>}
      <Paper withBorder p="md" radius="md">
        <Title order={5} mb="xs">{t('bcm.levelTitle')}</Title>
        <Row label={t('bcm.level')}><StatusChip tone="neutral" size="sm">{t(`bcm.levels.${String(f.level)}`, { defaultValue: String(f.level) })}</StatusChip> {isLeaf ? t('bcm.leaf') : t('bcm.node')}</Row>
        <Row label={t('bcm.provisionalCriticality')}><BiaChip code={f.bia_criticality as string} /></Row>
        <Row label={t('bcm.ownCriticality')}><BiaChip code={f.own_criticality as string} /></Row>
      </Paper>
      <Paper withBorder p="md" radius="md">
        <Title order={5} mb="xs">{t('bcm.timesTitle')}</Title>
        {isLeaf && <Row label={t('bcm.slHomogeneous')}>{f.sl_homogeneous ? t('common.yes') : t('common.no')}</Row>}
        {isLeaf && !!f.sl_homogeneous && <Row label={t('bcm.rtoSingle')}>{formatDuration(f.rto_single as number | null, t)}</Row>}
        {isLeaf && !f.sl_homogeneous && <Row label={t('bcm.rtoOutside')}>{formatDuration(f.rto_outside as number | null, t)}</Row>}
        <Row label={t('bcm.rtoReference')}>{formatDuration(rto, t)}</Row>
        <Row label={t('bcm.rpo')}>{formatDuration(f.rpo as number | null, t)}</Row>
        {windows.length > 0 && (
          <Table.ScrollContainer minWidth={520} mt="sm">
            <Table verticalSpacing="xs">
              <Table.Thead><Table.Tr><Table.Th>{t('bcm.window')}</Table.Th><Table.Th>{t('bcm.windowWhen')}</Table.Th><Table.Th>{t('bcm.windowRto')}</Table.Th><Table.Th>{t('bcm.windowWhy')}</Table.Th></Table.Tr></Table.Thead>
              <Table.Tbody>
                {windows.map((w, i) => (
                  <Table.Tr key={i}>
                    <Table.Td>{w.label}</Table.Td>
                    <Table.Td>{(w.weekdays ?? []).map(dayName).join(', ')} {w.time_from}–{w.time_to}{w.date_from ? ` (${w.date_from} → ${w.date_to ?? ''})` : ''}</Table.Td>
                    <Table.Td>{formatDuration(w.rto, t)}</Table.Td>
                    <Table.Td>{w.rto_rationale}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
      </Paper>
      <Paper withBorder p="md" radius="md">
        <Title order={5} mb="xs">{t('bcm.impactTitle')}</Title>
        {Object.keys(table).length === 0 ? <Text size="sm" c="dimmed">{t('bcm.noImpact')}</Text> : (
          <Table verticalSpacing="xs">
            <Table.Thead><Table.Tr><Table.Th>{t('bcm.band')}</Table.Th><Table.Th>{t('bcm.impact')}</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {(bands.data?.items ?? []).map((b) => (
                <Table.Tr key={b.code}><Table.Td>{label(b.labels, b.code)}</Table.Td><Table.Td><BiaChip code={table[b.code]} /></Table.Td></Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
      </Paper>
      <Paper withBorder p="md" radius="md">
        <Title order={5} mb="xs">{t('bcm.nisTitle')}</Title>
        <Row label={t('bcm.macroAreas')}>
          {macros.length === 0 ? '—' : macros.map((m) => `${macroLabel(m.macro_area)}${m.category ? ` (${catLabel(m.category)})` : ''}`).join(', ')}
        </Row>
        <Row label={t('bcm.regulations')}>{regs.length === 0 ? '—' : regs.map(regLabel).join(', ')}</Row>
      </Paper>
    </Stack>
  )
}
