import { Alert, Button, Group, NumberInput, Stack, Text, TextInput, Textarea, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { errorMessage } from '../../errors'

interface Settings { public_url: string; link_extra_days: number; otp_minutes: number; session_minutes: number; intro_it: string; intro_en: string }

/** Portale fornitori (§3.2/§9.6): indirizzo pubblico, durata del link e del codice, testo informativo. */
export function PortalAdmin() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['portal-settings'], queryFn: () => api<Settings>('/suppliers/portal-settings/') })
  const [s, setS] = useState<Settings | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => { if (q.data) setS(q.data) }, [q.data])
  const save = useMutation({
    mutationFn: () => api<Settings>('/suppliers/portal-settings/', { method: 'PUT', body: s }),
    onSuccess: (r) => { setS(r); setError(null); void qc.invalidateQueries({ queryKey: ['portal-settings'] }); notifications.show({ color: 'green', message: t('entity.saved') }) },
    onError: (e) => setError(errorMessage(t, e)),
  })
  if (!s) return null
  return (
    <Stack gap="md" maw={760}>
      <Stack gap={2}>
        <Title order={3}>{t('portal.admin.title')}</Title>
        <Text size="sm" c="dimmed">{t('portal.admin.help')}</Text>
      </Stack>
      <TextInput label={t('portal.admin.publicUrl')} description={t('portal.admin.publicUrlHelp')} placeholder="https://portale.azienda.it" value={s.public_url} onChange={(e) => setS({ ...s, public_url: e.currentTarget.value })} />
      <Group align="flex-start">
        <NumberInput label={t('portal.admin.linkDays')} description={t('portal.admin.linkDaysHelp')} min={0} max={90} value={s.link_extra_days} onChange={(v) => setS({ ...s, link_extra_days: Number(v) || 0 })} w={220} />
        <NumberInput label={t('portal.admin.otpMinutes')} description={t('portal.admin.otpMinutesHelp')} min={1} max={60} value={s.otp_minutes} onChange={(v) => setS({ ...s, otp_minutes: Number(v) || 10 })} w={220} />
        <NumberInput label={t('portal.admin.sessionMinutes')} description={t('portal.admin.sessionMinutesHelp')} min={5} max={480} value={s.session_minutes} onChange={(v) => setS({ ...s, session_minutes: Number(v) || 60 })} w={220} />
      </Group>
      <Textarea label={`${t('portal.admin.intro')} (IT)`} description={t('portal.admin.introHelp')} autosize minRows={3} maxLength={5000} value={s.intro_it} onChange={(e) => setS({ ...s, intro_it: e.currentTarget.value })} />
      <Textarea label={`${t('portal.admin.intro')} (EN)`} autosize minRows={3} maxLength={5000} value={s.intro_en} onChange={(e) => setS({ ...s, intro_en: e.currentTarget.value })} />
      {error && <Alert color="red" role="alert">{error}</Alert>}
      <Group><Button loading={save.isPending} onClick={() => save.mutate()}>{t('common.save')}</Button></Group>
    </Stack>
  )
}
