import { Button, Drawer, Stack, Table, Text } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { EmptyState } from '../ui/EmptyState'
import { Notice } from '../ui/Notice'
import { StatusChip } from '../ui/StatusChip'
import { useCatalogLabel } from './common'

interface Matrix {
  levels: string[]
  requirements_with_level: number
  systems: { id: string; code: string; name: string; applied: string | null; category: string | null; counts: Record<string, { applicable: number; not_implemented: number }> }[]
}
interface Detail { applied: string | null; results: { id: string; name: string; framework: string; level: string; conditions: string; state: string | null; state_origin: string | null; not_implemented: boolean }[] }

/** Matrice sistemi × livelli di mitigazione (§12.6bis): requisiti applicabili e non attuati, con dettaglio per sistema. */
export function MitigationMatrix({ onOpenRequirement }: { onOpenRequirement: (id: string) => void }) {
  const { t } = useTranslation()
  const stateLabel = useCatalogLabel('requirement_status_weights')
  const q = useQuery({ queryKey: ['mitigation-matrix'], queryFn: () => api<Matrix>('/compliance/mitigation/') })
  const [system, setSystem] = useState<{ id: string; name: string } | null>(null)
  const detail = useQuery({ queryKey: ['mitigation-detail', system?.id], enabled: !!system, queryFn: () => api<Detail>(`/compliance/mitigation/${system!.id}/`) })
  if (!q.data) return null
  return (
    <Stack>
      <Text size="sm" c="dimmed" maw={760}>{t('bcm.matrixHelp')}</Text>
      {q.data.requirements_with_level === 0 && <Notice tone="info" role="status"><Text size="sm">{t('bcm.noLevelledRequirements')}</Text></Notice>}
      {q.data.systems.length === 0 ? <EmptyState title={t('bcm.noSystemsTitle')} text={t('bcm.noSystemsText')} /> : (
        <Table.ScrollContainer minWidth={640}>
          <Table verticalSpacing="xs">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('bcm.system')}</Table.Th><Table.Th>{t('bcm.levelApplied')}</Table.Th>
                {q.data.levels.map((l) => <Table.Th key={l}>{l}</Table.Th>)}<Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {q.data.systems.map((s) => (
                <Table.Tr key={s.id}>
                  <Table.Td>{s.code} {s.name}</Table.Td>
                  <Table.Td>{s.applied ? <StatusChip tone="info" size="sm">{s.applied}</StatusChip> : '—'}</Table.Td>
                  {q.data!.levels.map((l) => {
                    const c = s.counts[l]
                    return <Table.Td key={l}>{c.applicable === 0 ? '—' : t('bcm.matrixCell', { applicable: c.applicable, open: c.not_implemented })}</Table.Td>
                  })}
                  <Table.Td><Button size="xs" variant="default" aria-label={t('bcm.matrixDetailFor', { name: s.name })} onClick={() => setSystem({ id: s.id, name: s.name })}>{t('bcm.matrixDetail')}</Button></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      <Drawer opened={!!system} onClose={() => setSystem(null)} position="right" size="lg" title={system?.name} closeButtonProps={{ 'aria-label': t('common.close') }}>
        {detail.data && detail.data.results.length === 0 && <Text size="sm" c="dimmed">{t('bcm.noApplicable')}</Text>}
        {detail.data && detail.data.results.length > 0 && (
          <Table verticalSpacing="xs">
            <Table.Thead><Table.Tr><Table.Th>{t('bcm.requirement')}</Table.Th><Table.Th>{t('bcm.level')}</Table.Th><Table.Th>{t('bcm.state')}</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {detail.data.results.map((r) => (
                <Table.Tr key={r.id}>
                  <Table.Td><Button variant="subtle" size="compact-sm" onClick={() => { setSystem(null); onOpenRequirement(r.id) }}>{r.framework} {r.name}</Button>{r.conditions && <Text size="xs" c="dimmed">{r.conditions}</Text>}</Table.Td>
                  <Table.Td>{r.level}</Table.Td>
                  <Table.Td><StatusChip tone={r.not_implemented ? 'warn' : 'ok'} size="sm">{r.state ? stateLabel(r.state) : t('bcm.noState')}</StatusChip>{r.state_origin === 'exception' ? ` ${t('bcm.exception')}` : ''}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
      </Drawer>
    </Stack>
  )
}
