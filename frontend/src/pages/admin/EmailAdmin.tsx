import { Alert, Button, Card, Checkbox, Group, NumberInput, PasswordInput, Select, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { StatusChip } from '../../components/ui/StatusChip'
import { errorMessage } from '../../errors'

interface Diag { steps: { step: string; ok: boolean; detail: string }[]; recommended: string | null }
interface Smtp { verify_certificate: boolean; enabled: boolean; host: string; port: number; security: string; username: string; password_set: boolean; from_email: string; from_name: string }
interface Settings { digest_weekday: number; digest_hour: number; default_reminder_days: number; ack_reminder_days: number }
interface Status {
  worker_alive: boolean; queue: Record<string, number>
  schedules: { key: string; enabled: boolean; last_run_at: string | null; next_run_at: string }[]
  failed: { id: string; kind: string; error: string; finished_at: string | null }[]
}

export function EmailAdmin() {
  return (
    <Stack>
      <SmtpCard />
      <SettingsCard />
      <StatusCard />
    </Stack>
  )
}

function SmtpCard() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['smtp'], queryFn: () => api<Smtp>('/notifications/admin/smtp/') })
  const [f, setF] = useState<Smtp | null>(null)
  const [password, setPassword] = useState('')
  const [to, setTo] = useState('')
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const [diag, setDiag] = useState<Diag | null>(null)
  useEffect(() => { if (q.data) setF(q.data) }, [q.data])
  const save = useMutation({
    mutationFn: () => api<Smtp>('/notifications/admin/smtp/', { method: 'PUT', body: { ...f, password } }),
    onSuccess: (d) => { qc.setQueryData(['smtp'], d); setPassword(''); notifications.show({ color: 'green', message: t('admin.saved') }) },
    onError: (e) => setMsg({ ok: false, text: errorMessage(t, e) }),
  })
  const test = useMutation({
    mutationFn: () => api<{ sent_to: string }>('/notifications/admin/smtp/test/', { method: 'POST', body: { to } }),
    onSuccess: (d) => setMsg({ ok: true, text: t('notifications.testSent', { to: d.sent_to }) }),
    onError: (e) => setMsg({ ok: false, text: errorMessage(t, e) }),
  })
  const diagnose = useMutation({
    mutationFn: () => api<Diag>('/notifications/admin/smtp/diagnose/', { method: 'POST', body: { host: f?.host, port: f?.port } }),
    onSuccess: setDiag,
    onError: (e) => setMsg({ ok: false, text: errorMessage(t, e) }),
  })
  if (!f) return null
  const set = (p: Partial<Smtp>) => setF({ ...f, ...p })
  return (
    <Card withBorder>
      <Title order={4} mb="sm">{t('notifications.smtpTitle')}</Title>
      <form onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
        <Stack gap="sm" maw={560}>
          <Checkbox label={t('notifications.smtpEnabled')} checked={f.enabled} onChange={(e) => set({ enabled: e.currentTarget.checked })} />
          <Group grow align="flex-start">
            <TextInput label={t('notifications.smtpHost')} value={f.host} onChange={(e) => set({ host: e.currentTarget.value })} />
            <NumberInput label={t('notifications.smtpPort')} min={1} max={65535} value={f.port} onChange={(v) => set({ port: Number(v) || 587 })} maw={120} />
          </Group>
          <Select label={t('notifications.smtpSecurity')} allowDeselect={false} value={f.security} onChange={(v) => v && set({ security: v })}
            data={[{ value: 'starttls', label: 'STARTTLS' }, { value: 'ssl', label: 'SSL/TLS' }, { value: 'none', label: t('notifications.smtpNone') }]} />
          <Checkbox label={t('notifications.smtpVerify')} description={t('notifications.smtpVerifyHelp')} checked={f.verify_certificate}
            onChange={(e) => set({ verify_certificate: e.currentTarget.checked })} />
          <TextInput label={t('notifications.smtpUser')} value={f.username} onChange={(e) => set({ username: e.currentTarget.value })} autoComplete="off" />
          <PasswordInput label={t('notifications.smtpPassword')} description={f.password_set ? t('notifications.smtpPasswordSet') : undefined}
            value={password} onChange={(e) => setPassword(e.currentTarget.value)} autoComplete="new-password" />
          <Group grow>
            <TextInput label={t('notifications.smtpFrom')} value={f.from_email} onChange={(e) => set({ from_email: e.currentTarget.value })} />
            <TextInput label={t('notifications.smtpFromName')} value={f.from_name} onChange={(e) => set({ from_name: e.currentTarget.value })} />
          </Group>
          <Group>
            <Button type="submit" loading={save.isPending}>{t('common.save')}</Button>
            <Button variant="default" loading={diagnose.isPending} onClick={() => { setDiag(null); setMsg(null); diagnose.mutate() }}>{t('notifications.diagnose')}</Button>
          </Group>
          {diag && (
            <Alert color="gray" title={t('notifications.diagnoseTitle')}>
              <Stack gap={2}>
                {diag.steps.map((st) => (
                  <Text key={st.step} size="sm">
                    <Text span fw={600}>{st.ok ? '✓' : '✗'} {t(`notifications.diag.${st.step}`, { defaultValue: st.step })}</Text>
                    {st.detail && <Text span c="dimmed"> — {st.detail}</Text>}
                  </Text>
                ))}
                <Text size="sm" mt={4}>
                  {diag.recommended ? t('notifications.diagRecommended', { mode: t(`notifications.diagMode.${diag.recommended}`) }) : t('notifications.diagNone')}
                </Text>
                {diag.recommended && diag.recommended !== f.security && (
                  <Group><Button size="xs" variant="light" onClick={() => set({ security: diag.recommended as string })}>{t('notifications.diagApply')}</Button></Group>
                )}
              </Stack>
            </Alert>
          )}
          <Group align="flex-end">
            <TextInput label={t('notifications.testTo')} type="email" value={to} onChange={(e) => setTo(e.currentTarget.value)} />
            <Button variant="default" loading={test.isPending} onClick={() => { setMsg(null); test.mutate() }}>{t('notifications.testSend')}</Button>
          </Group>
          {msg && <Alert color={msg.ok ? 'teal' : 'red'} role="alert">{msg.text}</Alert>}
        </Stack>
      </form>
    </Card>
  )
}

function SettingsCard() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['notif-settings'], queryFn: () => api<Settings>('/notifications/admin/settings/') })
  const [s, setS] = useState<Settings | null>(null)
  useEffect(() => { if (q.data) setS(q.data) }, [q.data])
  const save = useMutation({
    mutationFn: () => api<Settings>('/notifications/admin/settings/', { method: 'PUT', body: s }),
    onSuccess: (d) => { qc.setQueryData(['notif-settings'], d); notifications.show({ color: 'green', message: t('admin.saved') }) },
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })
  if (!s) return null
  const days = [0, 1, 2, 3, 4, 5, 6].map((d) => ({ value: String(d), label: t(`notifications.weekday.${d}`) }))
  return (
    <Card withBorder>
      <Title order={4} mb="sm">{t('notifications.settingsTitle')}</Title>
      <Group align="flex-end">
        <Select label={t('notifications.digestWeekday')} allowDeselect={false} data={days} value={String(s.digest_weekday)} onChange={(v) => v && setS({ ...s, digest_weekday: Number(v) })} />
        <NumberInput label={t('notifications.digestHour')} min={0} max={23} value={s.digest_hour} onChange={(v) => setS({ ...s, digest_hour: Number(v) || 0 })} maw={120} />
        <NumberInput label={t('notifications.reminderDays')} min={0} max={90} value={s.default_reminder_days} onChange={(v) => setS({ ...s, default_reminder_days: Number(v) || 0 })} maw={160} />
        <NumberInput label={t('notifications.ackReminderDays')} description={t('notifications.ackReminderHelp')} min={1} max={90} value={s.ack_reminder_days} onChange={(v) => setS({ ...s, ack_reminder_days: Number(v) || 7 })} maw={260} />
        <Button loading={save.isPending} onClick={() => save.mutate()}>{t('common.save')}</Button>
      </Group>
    </Card>
  )
}

function StatusCard() {
  const { t, i18n } = useTranslation()
  const q = useQuery({ queryKey: ['jobs-status'], queryFn: () => api<Status>('/jobs/status/'), refetchInterval: 30_000 })
  if (!q.data) return null
  const d = (v: string | null) => (v ? new Date(v).toLocaleString(i18n.resolvedLanguage) : '—')
  return (
    <Card withBorder>
      <Group mb="sm" gap="sm">
        <Title order={4}>{t('notifications.workerTitle')}</Title>
        <StatusChip tone={q.data.worker_alive ? 'ok' : 'critical'}>{q.data.worker_alive ? t('notifications.workerOk') : t('notifications.workerDown')}</StatusChip>
      </Group>
      <Group gap="xs" mb="sm">
        {Object.entries(q.data.queue).map(([k, v]) => <StatusChip key={k} tone={k === 'failed' && v > 0 ? 'critical' : 'neutral'} size="sm">{t(`notifications.queue.${k}`)}: {v}</StatusChip>)}
      </Group>
      <Table verticalSpacing="xs" fz="sm">
        <Table.Thead><Table.Tr><Table.Th>{t('notifications.schedule')}</Table.Th><Table.Th>{t('notifications.lastRun')}</Table.Th><Table.Th>{t('notifications.nextRun')}</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>
          {q.data.schedules.map((s) => <Table.Tr key={s.key}><Table.Td>{s.key}{!s.enabled && ` (${t('notifications.disabled')})`}</Table.Td><Table.Td>{d(s.last_run_at)}</Table.Td><Table.Td>{d(s.next_run_at)}</Table.Td></Table.Tr>)}
        </Table.Tbody>
      </Table>
      {q.data.failed.length > 0 && (
        <Stack gap={4} mt="sm">
          <Text fw={600} size="sm">{t('notifications.failedJobs')}</Text>
          {q.data.failed.map((j) => <Text key={j.id} size="xs" c="dimmed">{j.kind} — {d(j.finished_at)} — {j.error}</Text>)}
        </Stack>
      )}
    </Card>
  )
}
