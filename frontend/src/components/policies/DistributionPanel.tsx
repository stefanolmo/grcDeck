import { Group, Paper, Progress, Stack, Table, Text } from '@mantine/core'
import { IconSend } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { EmptyState } from '../ui/EmptyState'
import { Notice } from '../ui/Notice'

interface Row {
  version: string; status: string; published_at: string | null
  distributions: { created_at: string; units: { id: string; name: string }[]; recipients: number; unreachable: string[] }[]
  total: number; read: number; percentage: number | null
  by_unit: { unit: string; total: number; read: number; percentage: number | null }[]
  users: { name: string; email: string; opened_at: string | null; acknowledged_at: string | null }[]
}

/** Diffusione di un documento: destinatari, prese visione per versione e per articolazione, persone non raggiungibili. */
export function DistributionPanel({ documentId }: { documentId: string }) {
  const { t, i18n } = useTranslation()
  const q = useQuery({ queryKey: ['distribution', documentId], queryFn: () => api<Row[]>(`/policies/documents/${documentId}/distribution/`) })
  const fmt = (s: string | null) => (s ? new Date(s).toLocaleString(i18n.resolvedLanguage) : '—')
  if (q.data && q.data.length === 0) return <EmptyState icon={<IconSend size={22} stroke={1.6} />} title={t('policies.distEmptyTitle')} text={t('policies.distEmptyText')} />
  return (
    <Stack gap="md">
      {(q.data ?? []).map((r) => (
        <Paper key={r.version} withBorder p="md" radius="md">
          <Stack gap="sm">
            <Group justify="space-between">
              <Text fw={700}>{t('policies.versionLabel', { number: r.version })}</Text>
              <Text size="sm" c="dimmed">{t(`states.document_version.${r.status}`, { defaultValue: r.status })} · {fmt(r.published_at)}</Text>
            </Group>
            {r.total === 0 ? <Text size="sm" c="dimmed">{t('policies.noRecipients')}</Text> : (
              <Group gap="sm" wrap="nowrap">
                <Progress value={r.percentage ?? 0} aria-label={t('policies.readProgress')} style={{ flex: 1 }} />
                <Text size="sm" fw={600}>{t('policies.readOf', { read: r.read, total: r.total })}{r.percentage !== null && ` (${r.percentage}%)`}</Text>
              </Group>
            )}
            {r.distributions.map((d, i) => d.unreachable.length > 0 && (
              <Notice key={i} tone="warn" role="status">{t('policies.unreachable', { count: d.unreachable.length, names: d.unreachable.join(', ') })}</Notice>
            ))}
            {r.by_unit.length > 0 && (
              <Table.ScrollContainer minWidth={420} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
                <Table>
                  <Table.Thead><Table.Tr>
                    <Table.Th>{t('policies.unit')}</Table.Th><Table.Th>{t('policies.recipients')}</Table.Th><Table.Th>{t('policies.read')}</Table.Th><Table.Th>%</Table.Th>
                  </Table.Tr></Table.Thead>
                  <Table.Tbody>
                    {r.by_unit.map((u) => (
                      <Table.Tr key={u.unit}><Table.Td>{u.unit}</Table.Td><Table.Td>{u.total}</Table.Td><Table.Td>{u.read}</Table.Td><Table.Td>{u.percentage ?? '—'}</Table.Td></Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </Table.ScrollContainer>
            )}
            {r.users.length > 0 && (
              <Table.ScrollContainer minWidth={480} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
                <Table>
                  <Table.Thead><Table.Tr>
                    <Table.Th>{t('policies.person')}</Table.Th><Table.Th>{t('policies.openedAt')}</Table.Th><Table.Th>{t('policies.readAt')}</Table.Th>
                  </Table.Tr></Table.Thead>
                  <Table.Tbody>
                    {r.users.map((u) => (
                      <Table.Tr key={u.email}><Table.Td>{u.name || u.email}</Table.Td><Table.Td>{fmt(u.opened_at)}</Table.Td><Table.Td>{u.acknowledged_at ? fmt(u.acknowledged_at) : t('policies.pending')}</Table.Td></Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </Table.ScrollContainer>
            )}
          </Stack>
        </Paper>
      ))}
    </Stack>
  )
}
