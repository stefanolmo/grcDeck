import { Button, Group, Loader, Select, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Entity, type Page } from '../../api'
import { errorMessage } from '../../errors'
import { EntityPage } from '../entity/EntityPage'
import { EmptyState } from '../ui/EmptyState'
import { StatusChip } from '../ui/StatusChip'
import { Notice } from '../ui/Notice'
import { PlanTransitions } from './PlanTransitions'
import { useEntityMeta } from './shared'

interface Checks { ready: boolean; problems: { type: string; id: string; name: string }[] }

/** Passo 7: piano di trattamento della campagna, con revisioni, controlli di invio e registrazione della delibera. */
export function PlanStep({ campaignId, running, status, onChanged }: { campaignId: string; running: boolean; status: string; onChanged: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const planMeta = useEntityMeta('treatment_plan')
  const itemMeta = useEntityMeta('treatment_item')
  const plans = useQuery({ queryKey: ['entities', 'treatment_plan', 'step', campaignId], queryFn: () => api<Page<Entity>>(`/risk/plans/?page_size=50&f.campaign=${campaignId}`) })
  const [sel, setSel] = useState<string | null>(null)
  const list = [...(plans.data?.results ?? [])].sort((a, b) => Number(b.fields.revision) - Number(a.fields.revision))
  useEffect(() => { if (!sel && list.length) setSel(list[0].id) }, [list, sel])
  const plan = list.find((p) => p.id === sel)
  const refresh = () => { void qc.invalidateQueries(); onChanged() }
  const create = useMutation({
    mutationFn: () => api<{ id: string }>(`/risk/campaigns/${campaignId}/plan/`, { method: 'POST', body: {} }),
    onSuccess: (r) => { setSel(r.id); refresh() },
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })
  const sync = useMutation({
    mutationFn: () => api(`/risk/plans/${plan!.id}/sync-items/`, { method: 'POST', body: {} }),
    onSuccess: () => { notifications.show({ color: 'green', message: t('risk.itemsSynced') }); refresh() },
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })
  const revise = useMutation({
    mutationFn: () => api<{ id: string }>(`/risk/plans/${plan!.id}/new-revision/`, { method: 'POST', body: {} }),
    onSuccess: (r) => { setSel(r.id); refresh() },
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })
  const editable = plan && ['draft', 'in_review'].includes(String(plan.fields.status))
  const checks = useQuery({ queryKey: ['plan-checks', plan?.id, plan?.version], enabled: !!editable, queryFn: () => api<Checks>(`/risk/plans/${plan!.id}/checks/`) })
  if (!planMeta || !itemMeta || plans.isLoading) return <Loader />
  if (!plan) {
    return (
      <EmptyState title={t('risk.noPlanTitle')} text={t('risk.noPlanText')}
        actions={running && planMeta.permissions.includes('create') ? [{ label: t('risk.createPlan'), onClick: () => create.mutate(), primary: true }] : undefined} />
    )
  }
  const st = String(plan.fields.status)
  const canRevise = ['submitted', 'approved'].includes(st) && status !== 'closed' && !list.some((p) => ['draft', 'in_review'].includes(String(p.fields.status)))
  return (
    <Stack>
      <Group justify="space-between" align="flex-end">
        <Group gap="sm" align="flex-end">
          {list.length > 1 && <Select label={t('risk.revision')} allowDeselect={false} w={200} value={plan.id} onChange={setSel}
            data={list.map((p) => ({ value: p.id, label: `${t('risk.revisionN', { n: p.fields.revision })} · ${t(`states.treatment_plan.${p.fields.status}`)}` }))} />}
          <Text fw={600}>{plan.name}</Text>
          <StatusChip tone={st === 'approved' ? 'ok' : st === 'draft' ? 'info' : 'neutral'}>{t(`states.treatment_plan.${st}`)}</StatusChip>
        </Group>
        <Group gap="sm">
          {editable && <Button variant="default" loading={sync.isPending} onClick={() => sync.mutate()}>{t('risk.syncItems')}</Button>}
          {canRevise && <Button variant="default" loading={revise.isPending} onClick={() => revise.mutate()}>{t('risk.newRevision')}</Button>}
        </Group>
      </Group>
      <PlanTransitions meta={planMeta} planId={plan.id} onChanged={refresh} />
      {st === 'approved' && (
        <Notice tone="ok">
          <Text fw={600} size="sm">{t('risk.approvedTitle')}</Text>
          <Text size="sm">{t('risk.approvedText', { date: String(plan.fields.approval_date), ref: String(plan.fields.resolution_reference) })}</Text>
        </Notice>
      )}
      {editable && checks.data && !checks.data.ready && (
        <Notice tone="warn" role="status">
          <Stack gap={2}>
            <Text fw={600} size="sm">{t('risk.notReadyTitle', { count: checks.data.problems.length })}</Text>
            {checks.data.problems.slice(0, 12).map((p, i) => <Text key={i} size="sm">{t(`risk.problem.${p.type}`, { defaultValue: p.type })}{p.name ? ` — ${p.name}` : ''}</Text>)}
            {checks.data.problems.length > 12 && <Text size="sm" c="dimmed">{t('risk.andMore', { count: checks.data.problems.length - 12 })}</Text>}
          </Stack>
        </Notice>
      )}
      <EntityPage key={plan.id} meta={itemMeta} embedded extraQuery={`&f.plan=${plan.id}`} />
    </Stack>
  )
}
