import { Alert, Button, Checkbox, Code, Group, NumberInput, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { errorMessage } from '../../errors'
import { Notice } from '../../components/ui/Notice'
import { StatusChip } from '../../components/ui/StatusChip'

interface Settings {
  enabled: boolean; base_url: string; client_id_set: boolean; client_secret_set: boolean; username_set: boolean; password_set: boolean; scope: string; verify_certificate: boolean; filter: string
  interval_minutes: number; lookback_days: number; mapping: Record<string, string | number>; default_mapping: Record<string, string | number>
  last_sync_at: string | null; last_ok: boolean; failing_since: string | null
}
interface Log { id: number; started_at: string; finished_at: string | null; created: number; updated: number; errors: number; ok: boolean; message: string; manual: boolean }
interface Test { ok: boolean; total: number; truncated: boolean; since: string; sample: { glpi_id: string; title: string; category: string; status: string }[] }
const MAPPING_KEYS = ['list_path', 'token_path', 'date_filter_field', 'id', 'title', 'description', 'status', 'category', 'requester', 'occurred_at', 'detected_at', 'closed_at', 'modified_at', 'url'] as const

/** Connettore GLPI (§10.2): API v2 con OAuth, filtro, intervallo, mappatura dei campi, prova e registro. */
export function GlpiAdmin() {
  const { t, i18n } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['glpi-settings'], queryFn: () => api<Settings>('/incidents/glpi/') })
  const logs = useQuery({ queryKey: ['glpi-log'], refetchInterval: 10_000, queryFn: () => api<{ logs: Log[] }>('/incidents/glpi/log/') })
  const [s, setS] = useState<Settings | null>(null)
  const [clientId, setClientId] = useState('')
  const [secret, setSecret] = useState('')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [map, setMap] = useState<Record<string, string>>({})
  const [error, setError] = useState<string | null>(null)
  const [test, setTest] = useState<Test | null>(null)
  useEffect(() => { if (q.data) { setS(q.data); setMap(Object.fromEntries(Object.entries(q.data.mapping).map(([k, v]) => [k, String(v)]))) } }, [q.data])
  const save = useMutation({
    mutationFn: () => api<Settings>('/incidents/glpi/', { method: 'PUT', body: { enabled: s!.enabled, base_url: s!.base_url, scope: s!.scope, verify_certificate: s!.verify_certificate, filter: s!.filter, interval_minutes: s!.interval_minutes, lookback_days: s!.lookback_days, mapping: Object.fromEntries(Object.entries(map).filter(([, v]) => v.trim())), ...(clientId ? { client_id: clientId } : {}), ...(secret ? { client_secret: secret } : {}), ...(username ? { username } : {}), ...(password ? { password } : {}) } }),
    onSuccess: (r) => { setS(r); setClientId(''); setSecret(''); setUsername(''); setPassword(''); setError(null); void qc.invalidateQueries({ queryKey: ['glpi-settings'] }); notifications.show({ color: 'green', message: t('entity.saved') }) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const run = useMutation({
    mutationFn: () => api<Test>('/incidents/glpi/test/', { method: 'POST' }),
    onSuccess: (r) => { setTest(r); setError(null) },
    onError: (e) => { setTest(null); setError(errorMessage(t, e)) },
  })
  const syncNow = useMutation({
    mutationFn: () => api('/incidents/glpi/sync/', { method: 'POST' }),
    onSuccess: () => { notifications.show({ color: 'green', message: t('glpi.syncQueued') }); window.setTimeout(() => void qc.invalidateQueries({ queryKey: ['glpi-log'] }), 4000) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const clear = useMutation({
    mutationFn: () => api<Settings>('/incidents/glpi/', { method: 'PUT', body: { clear_credentials: true } }),
    onSuccess: (r) => { setS(r); void qc.invalidateQueries({ queryKey: ['glpi-settings'] }) },
  })
  if (!s) return null
  const lang = i18n.resolvedLanguage
  return (
    <Stack gap="md" maw={900}>
      <Stack gap={2}>
        <Title order={3}>{t('glpi.title')}</Title>
        <Text size="sm" c="dimmed">{t('glpi.help')}</Text>
      </Stack>
      <Notice tone="warn" role="status">{t('glpi.verifyDoc')}</Notice>
      {!s.last_ok && <Notice tone="critical" role="alert">{t('glpi.failing', { date: s.failing_since ? new Date(s.failing_since).toLocaleString(lang) : '' })}</Notice>}
      <Checkbox label={t('glpi.enabled')} checked={s.enabled} onChange={(e) => setS({ ...s, enabled: e.currentTarget.checked })} />
      <TextInput label={t('glpi.baseUrl')} description={t('glpi.baseUrlHelp')} placeholder="https://glpi.azienda.local" value={s.base_url} onChange={(e) => setS({ ...s, base_url: e.currentTarget.value })} />
      <Group align="flex-start" grow>
        <TextInput label={t('glpi.clientId')} description={s.client_id_set ? t('glpi.credentialSet') : undefined} value={clientId} onChange={(e) => setClientId(e.currentTarget.value)} autoComplete="off" />
        <TextInput label={t('glpi.clientSecret')} description={s.client_secret_set ? t('glpi.credentialSet') : undefined} type="password" value={secret} onChange={(e) => setSecret(e.currentTarget.value)} autoComplete="new-password" />
      </Group>
      <Group align="flex-start" grow>
        <TextInput label={t('glpi.username')} description={s.username_set ? t('glpi.credentialSet') : t('glpi.userHelp')} value={username} onChange={(e) => setUsername(e.currentTarget.value)} autoComplete="off" />
        <TextInput label={t('glpi.password')} description={s.password_set ? t('glpi.credentialSet') : undefined} type="password" value={password} onChange={(e) => setPassword(e.currentTarget.value)} autoComplete="new-password" />
      </Group>
      <Group align="flex-start">
        <TextInput label={t('glpi.scope')} w={160} value={s.scope} onChange={(e) => setS({ ...s, scope: e.currentTarget.value })} />
        <NumberInput label={t('glpi.interval')} min={1} max={1440} w={190} value={s.interval_minutes} onChange={(v) => setS({ ...s, interval_minutes: Number(v) || 15 })} />
        <NumberInput label={t('glpi.lookback')} description={t('glpi.lookbackHelp')} min={1} max={3650} w={260} value={s.lookback_days} onChange={(v) => setS({ ...s, lookback_days: Number(v) || 90 })} />
      </Group>
      <Checkbox label={t('glpi.verifyCert')} checked={s.verify_certificate} onChange={(e) => setS({ ...s, verify_certificate: e.currentTarget.checked })} />
      <TextInput label={t('glpi.filter')} description={t('glpi.filterHelp')} placeholder="category.name=like=*Sicurezza*" value={s.filter} onChange={(e) => setS({ ...s, filter: e.currentTarget.value })} />
      <Stack gap="xs">
        <Title order={5}>{t('glpi.mapping')}</Title>
        <Text size="sm" c="dimmed">{t('glpi.mappingHelp')}</Text>
        <Group align="flex-start" gap="sm">
          {MAPPING_KEYS.map((k) => (
            <TextInput key={k} label={t(`glpi.map.${k}`)} placeholder={String(s.default_mapping[k] ?? '')} w={250} value={map[k] ?? ''} onChange={(e) => setMap({ ...map, [k]: e.currentTarget.value })} />
          ))}
        </Group>
      </Stack>
      {error && <Alert color="red" role="alert">{error}</Alert>}
      <Group>
        <Button loading={save.isPending} onClick={() => save.mutate()}>{t('common.save')}</Button>
        <Button variant="default" loading={run.isPending} onClick={() => run.mutate()}>{t('glpi.test')}</Button>
        <Button variant="default" loading={syncNow.isPending} disabled={!s.client_secret_set} onClick={() => syncNow.mutate()}>{t('glpi.syncNow')}</Button>
        {(s.client_id_set || s.client_secret_set || s.username_set || s.password_set) && <Button variant="subtle" color="red" onClick={() => clear.mutate()}>{t('glpi.clear')}</Button>}
      </Group>
      {test && (
        <Notice tone="ok" role="status">
          <Text size="sm" fw={600}>{t('glpi.testOk', { count: test.total, since: test.since })}{test.truncated ? ` ${t('glpi.truncated')}` : ''}</Text>
          {test.sample.map((x) => <Text key={x.glpi_id} size="sm">#{x.glpi_id} · {x.title} <Code>{x.category || '—'}</Code> {x.status}</Text>)}
        </Notice>
      )}
      <Stack gap="xs">
        <Title order={5}>{t('glpi.log')}</Title>
        {logs.data && logs.data.logs.length === 0 ? <Text size="sm" c="dimmed">{t('glpi.logEmpty')}</Text> : (
          <Table.ScrollContainer minWidth={620} mah={320} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
            <Table fz="xs">
              <Table.Thead><Table.Tr><Table.Th>{t('glpi.logAt')}</Table.Th><Table.Th>{t('glpi.logResult')}</Table.Th><Table.Th>{t('glpi.logNew')}</Table.Th><Table.Th>{t('glpi.logUpdated')}</Table.Th><Table.Th>{t('glpi.logErrors')}</Table.Th><Table.Th>{t('glpi.logMessage')}</Table.Th></Table.Tr></Table.Thead>
              <Table.Tbody>
                {(logs.data?.logs ?? []).map((l) => (
                  <Table.Tr key={l.id}>
                    <Table.Td>{new Date(l.started_at).toLocaleString(lang)}{l.manual ? ` (${t('glpi.manual')})` : ''}</Table.Td>
                    <Table.Td><StatusChip tone={l.ok ? 'ok' : 'critical'} size="sm">{l.ok ? t('glpi.ok') : t('glpi.ko')}</StatusChip></Table.Td>
                    <Table.Td>{l.created}</Table.Td><Table.Td>{l.updated}</Table.Td><Table.Td>{l.errors}</Table.Td><Table.Td>{l.message || '—'}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
      </Stack>
    </Stack>
  )
}
