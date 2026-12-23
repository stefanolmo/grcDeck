import { Anchor, Button, Group, Loader, Stack, Stepper, Text, Title } from '@mantine/core'
import { IconDownload } from '@tabler/icons-react'
import { useQueryClient } from '@tanstack/react-query'
import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { EmptyState } from '../ui/EmptyState'
import { Notice } from '../ui/Notice'
import { StatusChip } from '../ui/StatusChip'
import { TransitionBar } from '../entity/TransitionBar'
import { AnalysisStep, FactorsStep, GroupsStep, IdentifyStep, SystemsStep } from './Steps'
import { PlanStep } from './PlanStep'
import { useCampaign, useEntityMeta, usePhases } from './shared'

const STEPS = ['systems', 'inputs', 'factors', 'groups', 'identify', 'analysis', 'plan'] as const
const EXPORT_PHASE: Record<(typeof STEPS)[number], string> = { systems: '1-2', inputs: '1-2', factors: '3', groups: '4', identify: '5', analysis: '6', plan: '7' }

/** Pagina della campagna: percorso a 7 passi (le fasi 1 e 2 stanno in un'unica tabella, come nella procedura). */
export function CampaignPage() {
  const { t } = useTranslation()
  const { campaignId = '' } = useParams()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const meta = useEntityMeta('risk_campaign')
  const camp = useCampaign(campaignId)
  const phases = usePhases(campaignId)
  const stepParam = params.get('step') as (typeof STEPS)[number] | null
  const step = Math.max(0, STEPS.indexOf(stepParam ?? 'systems'))
  const setStep = (i: number) => setParams((p) => { const n = new URLSearchParams(p); n.set('step', STEPS[i]); n.delete('open'); return n }, { replace: true })
  const refresh = () => { void qc.invalidateQueries({ queryKey: ['phases'] }); void qc.invalidateQueries({ queryKey: ['entity', 'risk_campaign'] }); void qc.invalidateQueries({ queryKey: ['entities'] }) }

  if (!meta || camp.isLoading) return <Loader />
  if (camp.isError || !camp.data) return <EmptyState title={t('entity.notFoundTitle')} text={t('entity.notFoundText')} actions={[{ label: t('risk.backToCampaigns'), onClick: () => navigate('/risk/campaigns') }]} />
  const c = camp.data
  const status = String(c.fields.status)
  const ph = phases.data
  const running = status === 'in_progress' || status === 'plan_submitted'
  const key = STEPS[step]
  return (
    <Stack>
      <Anchor component="button" type="button" size="sm" onClick={() => navigate('/risk/campaigns')} ta="left">← {t('risk.backToCampaigns')}</Anchor>
      <Group justify="space-between" align="flex-start">
        <Stack gap={2}>
          <Group gap="sm"><Title order={2}>{c.name}</Title><StatusChip tone={status === 'closed' ? 'neutral' : status === 'draft' ? 'info' : 'ok'}>{t(`states.risk_campaign.${status}`)}</StatusChip></Group>
          <Text size="sm" c="dimmed">{String(c.fields.campaign_code)} · {t('fields.risk_campaign.year')} {String(c.fields.year)}</Text>
        </Stack>
        <Button component="a" variant="default" leftSection={<IconDownload size={16} />} href={`/api/risk/campaigns/${c.id}/export/${EXPORT_PHASE[key]}/`}>{t('risk.exportStep')}</Button>
      </Group>
      <TransitionBar meta={meta} id={c.id} onChanged={refresh} />
      {ph?.systems.to_review ? (
        <Notice tone="warn" role="status"><Text size="sm">{t('risk.newBia', { count: ph.systems.to_review })}</Text></Notice>
      ) : null}
      {status === 'draft' && <EmptyState title={t('risk.draftTitle')} text={t('risk.draftText')} />}
      {running || status === 'closed' ? (
        <>
          <Stepper active={step} onStepClick={setStep} size="sm" allowNextStepsSelect>
            {STEPS.map((s) => (
              <Stepper.Step key={s} label={t(`risk.steps.${s}`)} description={stepSummary(s, ph, t)} />
            ))}
          </Stepper>
          <Text size="sm" c="dimmed" maw={820}>{t(`risk.stepHelp.${key}`)}</Text>
          {(key === 'systems' || key === 'inputs') && <SystemsStep campaignId={c.id} running={running} onChanged={refresh} mode={key} />}
          {key === 'factors' && <FactorsStep campaignId={c.id} running={running} onChanged={refresh} />}
          {key === 'groups' && <GroupsStep campaignId={c.id} />}
          {key === 'identify' && <IdentifyStep campaignId={c.id} running={running} onChanged={refresh} />}
          {key === 'analysis' && <AnalysisStep campaignId={c.id} />}
          {key === 'plan' && <PlanStep campaignId={c.id} running={running} status={status} onChanged={refresh} />}
        </>
      ) : null}
    </Stack>
  )
}

function stepSummary(s: (typeof STEPS)[number], ph: ReturnType<typeof usePhases>['data'], t: TFunction): string | undefined {
  if (!ph) return undefined
  if (s === 'systems') return t('risk.sum.systems', { count: ph.systems.included })
  if (s === 'inputs') return undefined
  if (s === 'groups') return t('risk.sum.groups', { count: ph.groups.total })
  if (s === 'identify') return t('risk.sum.applicable', { count: ph.assessments.applicable })
  if (s === 'analysis') return t('risk.sum.evaluated', { done: ph.assessments.evaluated, total: ph.assessments.applicable })
  if (s === 'plan') return ph.plan ? t(`states.treatment_plan.${ph.plan.status}`) : t('risk.sum.noPlan')
  return undefined
}
