import { Anchor, Badge, Card, Group, Progress, Select, Stack, Table, Text, Title } from '@mantine/core'
import { IconCalendarEvent, IconChecklist, IconShieldCheck } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { useLabel } from '../../meta'
import { CountdownChip } from '../incidents/common'
import { BandChip } from '../risk/shared'
import { EmptyState } from '../ui/EmptyState'
import { Notice } from '../ui/Notice'
import { StatusChip, type Tone } from '../ui/StatusChip'
import { HeatMatrix } from './HeatMatrix'
import type { ComplianceData, Counters, DGroup, Deadlines, RisksData } from './types'

function Section({ icon, title, help, right, children }: { icon: React.ReactNode; title: string; help?: string; right?: React.ReactNode; children: React.ReactNode }) {
  return (
    <Card withBorder radius="md" p="lg" component="section" aria-label={title}>
      <Stack gap="md">
        <Group justify="space-between" align="flex-start" wrap="nowrap">
          <Group gap="sm" wrap="nowrap">{icon}<Stack gap={0}><Title order={4}>{title}</Title>{help && <Text size="xs" c="dimmed">{help}</Text>}</Stack></Group>
          {right}
        </Group>
        {children}
      </Stack>
    </Card>
  )
}

export function CountersRow({ data }: { data: Counters }) {
  const { t } = useTranslation()
  return (
    <Group gap="md" align="stretch" wrap="wrap">
      {data.items.map((c) => (
        <Card key={c.key} withBorder radius="md" p="md" miw={190} component={Link} to={c.link} style={{ textDecoration: 'none' }}>
          <Text size="xs" c="dimmed">{t(`dashboard.counter.${c.key}`)}</Text>
          <Text fz={32} fw={700} lh={1.1} c="var(--grace-heading)">{c.count}</Text>
        </Card>
      ))}
    </Group>
  )
}

const dateFmt = (v: string | undefined, lang?: string) => (v ? new Date(`${v.slice(0, 10)}T00:00:00`).toLocaleDateString(lang) : '')

function GroupBlock({ g, soon, inherit }: { g: DGroup; soon: number; inherit?: boolean }) {
  const { t, i18n } = useTranslation()
  const label = useLabel()
  const lang = i18n.resolvedLanguage
  const critical = g.key.endsWith('overdue') || g.key === 'assessments_late' || g.key === 'incident_notifications'
  return (
    <Stack gap={6}>
      <Group justify="space-between" wrap="nowrap">
        <Anchor component={Link} to={g.link} fw={600} size="sm" underline="always" c={inherit ? 'inherit' : undefined}>{t(`dashboard.groups.${g.key}`, { days: soon })}</Anchor>
        <StatusChip tone={g.count === 0 ? 'neutral' : critical ? 'critical' : 'warn'} size="sm">{g.key === 'acknowledgements_missing' ? t('dashboard.pendingN', { count: g.count }) : g.count}</StatusChip>
      </Group>
      {g.count === 0 ? <Text size="xs" c="dimmed">{t('dashboard.none')}</Text> : g.items.map((i) => (
        <Group key={`${i.id}-${i.step ?? ''}`} justify="space-between" wrap="nowrap" gap="xs">
          <Anchor component={Link} to={i.path} size="sm" lineClamp={1} underline="always" c={inherit ? 'inherit' : undefined}>{i.label}{i.step ? ` · ${label(i.label_obj, i.step)}` : ''}</Anchor>
          {g.key === 'incident_notifications'
            ? <CountdownChip row={{ due_at: i.due_at ?? null, window_start: i.window_start ?? null, status: 'to_send', sent_at: null }} />
            : i.count !== undefined ? <Text size="xs" c="dimmed">{t('dashboard.pendingN', { count: i.count })}</Text>
            : <Text size="xs" c="dimmed">{dateFmt(i.date, lang)}</Text>}
        </Group>
      ))}
      {g.count > g.items.length && <Anchor component={Link} to={g.link} size="xs" underline="always" c={inherit ? 'inherit' : undefined}>{t('dashboard.showAll', { count: g.count })}</Anchor>}
      {g.unit_ignored && <Text size="xs" c="dimmed">{t('dashboard.unitIgnored')}</Text>}
    </Stack>
  )
}

export function DeadlinesWidget({ data }: { data: Deadlines }) {
  const { t } = useTranslation()
  const pinned = data.groups.filter((g) => g.pinned)
  const rest = data.groups.filter((g) => !g.pinned)
  return (
    <Section icon={<IconCalendarEvent size={22} stroke={1.6} />} title={t('dashboard.deadlines')} help={t('dashboard.deadlinesHelp', { days: data.soon_days })}>
      {pinned.map((g) => (
        <Notice key={g.key} tone="critical" role="status"><GroupBlock g={g} soon={data.soon_days} inherit /></Notice>
      ))}
      <div className="grace-dash-grid">
        {rest.map((g) => <GroupBlock key={g.key} g={g} soon={data.soon_days} />)}
      </div>
    </Section>
  )
}

function Bar({ value, label, tone }: { value: number | null; label: string; tone?: Tone }) {
  return (
    <Progress value={value ?? 0} aria-label={label} color={tone === 'critical' ? 'red' : value !== null && value < 50 ? 'orange' : 'grace'} size="md" radius="sm" />
  )
}

export function RisksWidget({ data, campaign, onCampaign, mine }: { data: RisksData; campaign: string | null; onCampaign: (v: string | null) => void; mine: boolean }) {
  const { t } = useTranslation()
  const r = data
  const picker = r.campaigns.length > 1 ? (
    <Select aria-label={t('dashboard.campaign')} allowDeselect={false} w={240} value={campaign ?? r.campaign?.id ?? null} onChange={onCampaign}
      data={r.campaigns.map((c) => ({ value: c.id, label: `${c.name} · ${t(`states.risk_campaign.${c.status}`, { defaultValue: c.status })}` }))} />
  ) : null
  if (!r.campaign || !r.scales) {
    return <Section icon={<IconShieldCheck size={22} stroke={1.6} />} title={t('dashboard.risks')} right={picker}><EmptyState title={t('dashboard.noCampaign')} text={t('dashboard.noCampaignText')} /></Section>
  }
  const p = r.progress!
  return (
    <Section icon={<IconShieldCheck size={22} stroke={1.6} />} title={t('dashboard.risks')} help={`${r.campaign.name} · ${t(`states.risk_campaign.${r.campaign.status}`, { defaultValue: r.campaign.status })}`} right={picker}>
      <Group gap="xs">
        {(r.bands ?? []).map((b) => <Group key={b.code} gap={6}><BandChip band={b.code} /><Text size="sm" fw={600}>{b.count}</Text></Group>)}
        <Text size="sm" c="dimmed">{t('dashboard.assessedRisks', { count: r.assessed ?? 0 })}</Text>
      </Group>
      {r.unit_ignored && <Text size="xs" c="dimmed">{t('dashboard.risksUnitIgnored')}</Text>}
      <Group align="flex-start" gap="xl" wrap="wrap">
        <HeatMatrix title={t('risk.inherent')} cells={r.inherent ?? []} probability={r.scales.probability} impact={r.scales.impact} bands={r.scales.bands} />
        <HeatMatrix title={t('risk.currentResidual')} cells={r.current ?? []} probability={r.scales.probability} impact={r.scales.impact} bands={r.scales.bands} />
        <HeatMatrix title={t('risk.expectedResidual')} cells={r.expected ?? []} probability={r.scales.probability} impact={r.scales.impact} bands={r.scales.bands} />
      </Group>
      <Group align="flex-start" gap="xl" wrap="wrap">
        <Stack gap={4} miw={260}>
          <Text fw={600} size="sm">{t('risk.byGroup')}</Text>
          <Table verticalSpacing={4} w="fit-content">
            <Table.Thead><Table.Tr><Table.Th>{t('fields.campaign_group.group')}</Table.Th>{r.scales.bands.map((b) => <Table.Th key={b.code}><BandChip band={b.code} /></Table.Th>)}</Table.Tr></Table.Thead>
            <Table.Tbody>
              {(r.by_group ?? []).map((g) => <Table.Tr key={g.group}><Table.Td>{g.group}</Table.Td>{g.bands.map((b) => <Table.Td key={b.code}>{b.count}</Table.Td>)}</Table.Tr>)}
            </Table.Tbody>
          </Table>
        </Stack>
        <Stack gap={4} style={{ flex: 1 }} miw={320}>
          <Text fw={600} size="sm">{t('dashboard.top10')}</Text>
          <Table verticalSpacing={4}>
            <Table.Thead><Table.Tr><Table.Th>{t('fields.risk_assessment.scenario')}</Table.Th><Table.Th>{t('fields.campaign_group.group')}</Table.Th><Table.Th>{t('risk.score')}</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {(r.top ?? []).map((x) => (
                <Table.Tr key={x.id}>
                  <Table.Td><Anchor component={Link} to={`${r.link}?step=analysis&view=registry`} size="sm" underline="always">{x.scenario} · {x.name}</Anchor></Table.Td>
                  <Table.Td>{x.group}</Table.Td>
                  <Table.Td><Group gap={6} wrap="nowrap"><Text size="sm" fw={600}>{x.score}</Text><BandChip band={x.band} /></Group></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Stack>
      </Group>
      <Stack gap={6}>
        <Text fw={600} size="sm">{t('dashboard.planProgress')}{p.plan_status ? ` · ${t(`states.treatment_plan.${p.plan_status}`, { defaultValue: p.plan_status })}` : ''}</Text>
        {p.items === 0 ? <Text size="sm" c="dimmed">{t('dashboard.noPlan')}</Text> : (
          <Group gap="xl" wrap="wrap">
            <Stack gap={2} w={260}><Text size="sm">{t('dashboard.itemsWithMeasures', { done: p.items_with_measures, total: p.items })}</Text><Bar value={p.items ? (p.items_with_measures / p.items) * 100 : 0} label={t('dashboard.itemsWithMeasuresShort')} /></Stack>
            <Stack gap={2} w={260}><Text size="sm">{t('dashboard.measuresDone', { done: p.completed, total: p.measures, verified: p.verified })}</Text><Bar value={p.measures ? (p.completed / p.measures) * 100 : 0} label={t('dashboard.measuresDoneShort')} /></Stack>
          </Group>
        )}
        {mine && <Text size="xs" c="dimmed">{t('dashboard.mineRisksNote')}</Text>}
      </Stack>
      <Anchor component={Link} to={r.link ?? '#'} size="sm" underline="always">{t('dashboard.openCampaign')}</Anchor>
    </Section>
  )
}

export function ComplianceWidget({ data, mine }: { data: ComplianceData; mine: boolean }) {
  const { t } = useTranslation()
  const pct = (v: number | null) => (v === null ? '—' : `${v}%`)
  return (
    <Section icon={<IconChecklist size={22} stroke={1.6} />} title={t('dashboard.compliance')} help={t('dashboard.complianceHelp')}>
      {mine && data.mine_ignored && <Text size="xs" c="dimmed">{t('dashboard.complianceMineIgnored')}</Text>}
      {data.frameworks.length === 0 && <EmptyState title={t('dashboard.noFramework')} text={t('dashboard.noFrameworkText')} />}
      <div className="grace-dash-grid">
        {data.frameworks.map((f) => (
          <Stack key={f.id} gap={6}>
            <Group justify="space-between">
              <Anchor component={Link} to={f.link} fw={700} underline="always">{f.name}</Anchor>
              <Text fw={700} size="lg">{pct(f.summary.percentage)}</Text>
            </Group>
            <Bar value={f.summary.percentage} label={`${f.name}: ${pct(f.summary.percentage)}`} />
            <Text size="xs" c="dimmed">{t('dashboard.fwCounts', { assessed: f.summary.assessed, total: f.summary.total, na: f.summary.not_assessed })}</Text>
            {f.functions.map((fn) => (
              <Group key={fn.code} gap="xs" wrap="nowrap">
                <Text size="sm" w={150} style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }} title={t(`compliance.functions.${fn.code}`, { defaultValue: '' })}>{fn.code} {t(`compliance.functions.${fn.code}`, { defaultValue: '' })}</Text>
                <div style={{ flex: 1 }}><Bar value={fn.percentage} label={`${fn.code}: ${pct(fn.percentage)}`} /></div>
                <Text size="sm" w={52} ta="right" fw={600}>{pct(fn.percentage)}</Text>
              </Group>
            ))}
          </Stack>
        ))}
      </div>
      <Group align="flex-start" gap="xl" wrap="wrap">
        <Stack gap={4} miw={280}>
          <Text fw={600} size="sm">{t('dashboard.notImplemented')} <Badge variant="light" color="grace">{data.not_implemented_total}</Badge></Text>
          {data.not_implemented.length === 0 ? <Text size="sm" c="dimmed">{t('dashboard.none')}</Text> : (
            <Table verticalSpacing={2} w="fit-content">
              <Table.Tbody>
                {data.not_implemented.map((n) => <Table.Tr key={`${n.framework}-${n.category}`}><Table.Td>{n.framework}</Table.Td><Table.Td>{n.category}</Table.Td><Table.Td fw={600}>{n.count}</Table.Td></Table.Tr>)}
              </Table.Tbody>
            </Table>
          )}
        </Stack>
        <Stack gap={4} miw={260}>
          <Anchor component={Link} to={data.ict.link} fw={600} size="sm" underline="always">{t('dashboard.ict')}</Anchor>
          <Text size="sm">{t('dashboard.ictRequirements', { count: data.ict.requirements, pct: pct(data.ict.summary.percentage) })}</Text>
          <Text size="sm">{t('dashboard.ictSystems', { count: data.ict.systems })}</Text>
          <Text size="sm">{t('dashboard.exceptions', { count: data.exceptions_open })}</Text>
          {data.unit_applied && <Text size="xs" c="dimmed">{t('dashboard.complianceUnit')}</Text>}
        </Stack>
      </Group>
    </Section>
  )
}
