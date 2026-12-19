import { Alert, Button, Group, Paper, Stack, Text, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconChecks } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { errorMessage } from '../../errors'
import { EmptyState } from '../ui/EmptyState'

interface Item {
  id: number; document: { id: string; code: string; name: string }; version: string; published_at: string | null
  opened_at: string | null; acknowledged_at: string | null; change_notes: string
}

/** «Da leggere»: il file si apre dal link (registra l'apertura), poi si conferma la presa visione. */
export function ToReadPage() {
  const { t, i18n } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['my-acks'], queryFn: () => api<{ pending: Item[]; done: Item[] }>('/policies/my-acknowledgements/') })
  const [error, setError] = useState<string | null>(null)
  const confirm = useMutation({
    mutationFn: (id: number) => api(`/policies/acknowledgements/${id}/confirm/`, { method: 'POST', body: {} }),
    onSuccess: () => { setError(null); notifications.show({ color: 'green', message: t('policies.confirmed') }); void qc.invalidateQueries({ queryKey: ['my-acks'] }) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const date = (s: string | null) => (s ? new Date(s).toLocaleDateString(i18n.resolvedLanguage) : '—')
  const row = (i: Item, done: boolean) => (
    <Paper key={i.id} withBorder p="md" radius="md">
      <Group justify="space-between" align="flex-start" wrap="nowrap">
        <Stack gap={4}>
          <Text fw={700}>{i.document.code} · {i.document.name} <Text span c="dimmed" fw={400}>{t('policies.versionLabel', { number: i.version })}</Text></Text>
          {i.change_notes && <Text size="sm" c="dimmed" lineClamp={3}>{i.change_notes}</Text>}
          <Text size="xs" c="dimmed">{t('policies.publishedOn', { date: date(i.published_at) })}</Text>
          {done && <Text size="xs" c="dimmed">{t('policies.readOn', { date: date(i.acknowledged_at) })}</Text>}
        </Stack>
        <Group gap="xs" wrap="nowrap">
          <Button component="a" size="xs" variant="default" href={`/api/policies/acknowledgements/${i.id}/file/`} onClick={() => window.setTimeout(() => void qc.invalidateQueries({ queryKey: ['my-acks'] }), 1500)}>
            {t('policies.openDocument')}
          </Button>
          {!done && (
            <Button size="xs" disabled={!i.opened_at} loading={confirm.isPending && confirm.variables === i.id} onClick={() => confirm.mutate(i.id)}
              title={i.opened_at ? undefined : t('policies.openFirst')}>
              {t('policies.confirmRead')}
            </Button>
          )}
        </Group>
      </Group>
    </Paper>
  )
  return (
    <Stack>
      <Stack gap={2}>
        <Title order={3}>{t('policies.toRead')}</Title>
        <Text size="sm" c="dimmed" maw={720}>{t('policies.toReadHelp')}</Text>
      </Stack>
      {error && <Alert color="red" role="alert">{error}</Alert>}
      {q.data && q.data.pending.length === 0 && <EmptyState icon={<IconChecks size={22} stroke={1.6} />} title={t('policies.toReadEmptyTitle')} text={t('policies.toReadEmptyText')} />}
      {(q.data?.pending ?? []).map((i) => row(i, false))}
      {q.data && q.data.done.length > 0 && (
        <>
          <Title order={4} mt="md">{t('policies.recentlyRead')}</Title>
          {q.data.done.map((i) => row(i, true))}
        </>
      )}
    </Stack>
  )
}
