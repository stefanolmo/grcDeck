import { Button, Checkbox, Group, Popover, Select, Stack, Switch, Text, Title } from '@mantine/core'
import { IconAdjustments } from '@tabler/icons-react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { api, type Entity, type Page } from '../api'
import { ComplianceWidget, CountersRow, DeadlinesWidget, RisksWidget } from '../components/dashboard/Widgets'
import type { DashboardData } from '../components/dashboard/types'
import { EmptyState } from '../components/ui/EmptyState'

const WIDGETS = ['counters', 'deadlines', 'risks', 'compliance'] as const
const STORE = 'grace-dashboard'

function load(): { hidden: string[]; mine: boolean; unit: string | null } {
  try { return { hidden: [], mine: false, unit: null, ...JSON.parse(localStorage.getItem(STORE) ?? '{}') } } catch { return { hidden: [], mine: false, unit: null } }
}

/** Cruscotto (§14): scadenze, rischi e conformità; ogni elemento apre la lista filtrata. Filtri nell'indirizzo, scelte personali nel browser. */
export function Dashboard() {
  const { t } = useTranslation()
  const [params, setParams] = useSearchParams()
  const saved = load()
  const [hidden, setHidden] = useState<string[]>(saved.hidden)
  const mine = params.has('mine') ? params.get('mine') === '1' : saved.mine
  const unit = params.has('unit') ? params.get('unit') : saved.unit
  const campaign = params.get('campaign')
  const persist = (patch: Partial<{ hidden: string[]; mine: boolean; unit: string | null }>) => localStorage.setItem(STORE, JSON.stringify({ ...load(), ...patch }))
  const setParam = (k: string, v: string | null) => setParams((p) => { const n = new URLSearchParams(p); if (v) n.set(k, v); else n.delete(k); return n }, { replace: true })
  const units = useQuery({ queryKey: ['dash-units'], staleTime: 120_000, retry: false, queryFn: () => api<Page<Entity>>('/inventory/organizations/?page_size=200&ordering=name') })
  const qs = new URLSearchParams({ ...(mine ? { mine: '1' } : {}), ...(unit ? { unit } : {}), ...(campaign ? { campaign } : {}) }).toString()
  const q = useQuery({
    queryKey: ['dashboard', qs], placeholderData: keepPreviousData, refetchInterval: 60_000,
    queryFn: () => api<DashboardData>(`/dashboard/?${qs}`),
  })
  const d = q.data
  const show = (w: string) => !hidden.includes(w)
  const toggle = (w: string) => { const next = hidden.includes(w) ? hidden.filter((x) => x !== w) : [...hidden, w]; setHidden(next); persist({ hidden: next }) }
  const available = d ? WIDGETS.filter((w) => d[w]) : []
  return (
    <Stack gap="lg">
      <Group justify="space-between" align="flex-end" wrap="wrap">
        <Title order={2}>{t('modules.dashboard')}</Title>
        <Group gap="md" align="flex-end">
          <Switch label={t('dashboard.onlyMine')} checked={mine} onChange={(e) => { const v = e.currentTarget.checked; setParam('mine', v ? '1' : '0'); persist({ mine: v }) }} />
          <Select aria-label={t('dashboard.unit')} placeholder={t('dashboard.allUnits')} clearable searchable w={240}
            data={(units.data?.results ?? []).map((u) => ({ value: u.id, label: u.name }))} value={unit}
            onChange={(v) => { setParam('unit', v); persist({ unit: v }) }} />
          <Popover withinPortal position="bottom-end" trapFocus>
            <Popover.Target><Button variant="default" leftSection={<IconAdjustments size={16} />}>{t('dashboard.widgets')}</Button></Popover.Target>
            <Popover.Dropdown>
              <Stack gap={6} role="group" aria-label={t('dashboard.widgets')}>{available.map((w) => <Checkbox key={w} label={t(`dashboard.widget.${w}`)} checked={show(w)} onChange={() => toggle(w)} />)}</Stack>
            </Popover.Dropdown>
          </Popover>
        </Group>
      </Group>
      {d && available.length === 0 && <EmptyState title={t('dashboard.emptyTitle')} text={t('dashboard.emptyText')} />}
      {d?.counters && show('counters') && <CountersRow data={d.counters} />}
      {d?.deadlines && show('deadlines') && <DeadlinesWidget data={d.deadlines} />}
      {d?.risks && show('risks') && <RisksWidget data={d.risks} campaign={campaign} onCampaign={(v) => setParam('campaign', v)} mine={mine} />}
      {d?.compliance && show('compliance') && <ComplianceWidget data={d.compliance} mine={mine} />}
      {!d && <Text c="dimmed">{t('common.loading')}</Text>}
    </Stack>
  )
}
