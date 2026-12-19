import { Badge, Group, List, Loader, Stack, Text, Title } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { useCatalog } from '../../catalogs'
import { useLabel } from '../../meta'
import { StatusChip } from '../ui/StatusChip'
import { Notice } from '../ui/Notice'

interface Support {
  threats: string[]; vulnerabilities: string[]; reference_criticality: string | null; residual_above_inherent: boolean; show_operation_context: boolean
  systems: { id: string; name: string; bia_criticality: string; context_factors: string[]; exceptions_notes: string; operation_types?: string[]; privileged?: boolean }[]
  requirements: { id: string; framework: string; name: string; link_type: string; state: string | null; group_exception: { state: string; note: string } | null }[]
}

/** Pannello di supporto della valutazione (sola lettura): minacce, sistemi del gruppo, requisiti con il loro stato. */
export function SupportPanel({ assessmentId }: { assessmentId: string }) {
  const { t } = useTranslation()
  const label = useLabel()
  const states = useCatalog('requirement_status_weights', false)
  const factors = useCatalog('context_factors', false)
  const ops = useCatalog('operation_types', false)
  const bia = useCatalog('bia_scale', false)
  const q = useQuery({ queryKey: ['support', assessmentId], queryFn: () => api<Support>(`/risk/assessments/${assessmentId}/support/`) })
  if (q.isLoading) return <Loader />
  const d = q.data
  if (!d) return null
  const lab = (cat: { data?: { items: { code: string; labels: Record<string, string> }[] } }, code: string) => label(cat.data?.items.find((i) => i.code === code)?.labels, code)
  const tone = (s: string | null) => (s === 'attuato' ? 'ok' : s === 'non_attuato' ? 'critical' : s === 'parzialmente_attuato' ? 'warn' : 'neutral')
  return (
    <Stack gap="md">
      {d.residual_above_inherent && <Notice tone="warn" role="status">{t('risk.residualAboveInherent')}</Notice>}
      <Stack gap={2}><Title order={5}>{t('fields.risk_scenario.threats')}</Title><List size="sm">{d.threats.map((x, i) => <List.Item key={i}>{x}</List.Item>)}</List></Stack>
      <Stack gap={2}><Title order={5}>{t('fields.risk_scenario.vulnerabilities')}</Title><List size="sm">{d.vulnerabilities.map((x, i) => <List.Item key={i}>{x}</List.Item>)}</List></Stack>
      <Stack gap={4}>
        <Group gap="xs"><Title order={5}>{t('risk.groupSystemsPanel')}</Title>{d.reference_criticality && <Badge variant="light">{t('risk.refCriticality')}: {lab(bia, d.reference_criticality)}</Badge>}</Group>
        {d.systems.map((s) => (
          <Stack key={s.id} gap={0}>
            <Text size="sm" fw={600}>{s.name} <Text span size="xs" c="dimmed">· {t('fields.campaign_system.bia_criticality')}: {s.bia_criticality ? lab(bia, s.bia_criticality) : '—'}</Text></Text>
            <Text size="xs" c="dimmed">{s.context_factors.map((f) => lab(factors, f)).join(', ') || '—'}{s.exceptions_notes ? ` · ${s.exceptions_notes}` : ''}</Text>
            {d.show_operation_context && <Text size="xs">{t('risk.operationContext')}: {s.privileged ? t('risk.privileged') : t('risk.notPrivileged')} · {(s.operation_types ?? []).map((o) => lab(ops, o)).join(', ') || '—'}</Text>}
          </Stack>
        ))}
      </Stack>
      <Stack gap={4}>
        <Title order={5}>{t('risk.relatedRequirements')}</Title>
        {d.requirements.length === 0 && <Text size="sm" c="dimmed">{t('risk.noRequirements')}</Text>}
        {d.requirements.map((r) => (
          <Group key={r.id} gap="xs" wrap="nowrap" align="flex-start">
            <Badge variant="default" size="sm">{t(`compliance.link${r.link_type === 'direct' ? 'Direct' : 'Support'}`)}</Badge>
            <Text size="sm">{r.framework} {r.name}</Text>
            <StatusChip tone={tone(r.state)} size="sm">{r.state ? lab(states, r.state) : t('compliance.notAssessedShort')}</StatusChip>
            {r.group_exception && <StatusChip tone={tone(r.group_exception.state)} size="sm">{t('risk.forGroup')}: {lab(states, r.group_exception.state)}</StatusChip>}
          </Group>
        ))}
      </Stack>
    </Stack>
  )
}
