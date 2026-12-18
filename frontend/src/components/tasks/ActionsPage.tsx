import { Button, Group, SegmentedControl, Stack, Text, Title } from '@mantine/core'
import { IconPlus } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import type { EntityMeta } from '../../api'
import { EntityDrawer } from '../entity/EntityDrawer'
import { EntityPage } from '../entity/EntityPage'
import { ImportExportMenu } from '../ImportExport'
import { ActionCalendar } from './ActionCalendar'
import { ActionKanban } from './ActionKanban'

const VIEWS = ['list', 'kanban', 'calendar'] as const
const SCOPES = ['all', 'mine', 'unit'] as const
const SCOPE_QUERY: Record<(typeof SCOPES)[number], string> = { all: '', mine: 'assigned_to=me', unit: 'unit=mine' }

/** Modulo Task: elenco, kanban per stato e calendario delle scadenze, con «le mie» e «della mia articolazione». */
export function ActionsPage({ meta }: { meta: EntityMeta }) {
  const { t } = useTranslation()
  const [params, setParams] = useSearchParams()
  const view = (VIEWS as readonly string[]).includes(params.get('view') ?? '') ? (params.get('view') as (typeof VIEWS)[number]) : 'list'
  const scope = (SCOPES as readonly string[]).includes(params.get('scope') ?? '') ? (params.get('scope') as (typeof SCOPES)[number]) : 'all'
  const open = params.get('open')
  const set = (k: string, v: string | null) => setParams((p) => { const n = new URLSearchParams(p); if (v) n.set(k, v); else n.delete(k); return n }, { replace: k !== 'open' || !v })
  const query = SCOPE_QUERY[scope]
  const canCreate = meta.permissions.includes('create')
  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <Stack gap={2}>
          <Title order={3}>{t('entities.action')}</Title>
          <Text size="sm" c="dimmed" maw={720}>{t('entityHelp.action')}</Text>
        </Stack>
        <Group gap="sm">
          <ImportExportMenu profile="entity:action" canImport={meta.permissions.includes('import')} canExport={meta.permissions.includes('export')} />
          {canCreate && <Button leftSection={<IconPlus size={16} />} onClick={() => set('open', 'new')}>{t('entityNew.action')}</Button>}
        </Group>
      </Group>
      <Group gap="md">
        <SegmentedControl aria-label={t('tasks.view')} value={view} onChange={(v) => set('view', v === 'list' ? null : v)}
          data={VIEWS.map((v) => ({ value: v, label: t(`tasks.views.${v}`) }))} />
        <SegmentedControl aria-label={t('tasks.scope')} value={scope} onChange={(v) => set('scope', v === 'all' ? null : v)}
          data={SCOPES.map((s) => ({ value: s, label: t(`tasks.scopes.${s}`) }))} />
      </Group>
      {view === 'list' && <EntityPage key={`${scope}`} meta={meta} embedded extraQuery={query ? `&${query}` : ''} />}
      {view === 'kanban' && <ActionKanban meta={meta} query={query} onOpen={(id) => set('open', id)} />}
      {view === 'calendar' && <ActionCalendar meta={meta} query={query} onOpen={(id) => set('open', id)} />}
      {view !== 'list' && open && <EntityDrawer key={open} meta={meta} id={open} onClose={() => set('open', null)} />}
    </Stack>
  )
}
