import { Card, Checkbox, Select, Stack, Table, Text, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api } from '../api'
import { errorMessage } from '../errors'

interface Prefs { digest: 'none' | 'daily' | 'weekly'; kinds: { kind: string; mandatory: boolean; in_app: boolean; email: boolean }[] }

/** Preferenze personali: frequenza del riepilogo e canali per tipo di evento (alcuni non disattivabili). */
export function NotificationPrefs() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['notif-prefs'], queryFn: () => api<Prefs>('/notifications/preferences/') })
  const save = useMutation({
    mutationFn: (body: Partial<Prefs>) => api<Prefs>('/notifications/preferences/', { method: 'PUT', body }),
    onSuccess: (d) => { qc.setQueryData(['notif-prefs'], d); notifications.show({ color: 'green', message: t('profile.saved') }) },
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })
  if (!q.data) return null
  return (
    <Card withBorder>
      <Title order={4} mb="sm">{t('notifications.prefsTitle')}</Title>
      <Stack gap="sm">
        <Select label={t('notifications.digest')} allowDeselect={false} value={q.data.digest}
          onChange={(v) => v && save.mutate({ digest: v as Prefs['digest'] })}
          data={[{ value: 'none', label: t('notifications.digestNone') }, { value: 'daily', label: t('notifications.digestDaily') }, { value: 'weekly', label: t('notifications.digestWeekly') }]} />
        <Table verticalSpacing="xs">
          <Table.Thead><Table.Tr>
            <Table.Th>{t('notifications.event')}</Table.Th><Table.Th ta="center">{t('notifications.inApp')}</Table.Th><Table.Th ta="center">{t('notifications.email')}</Table.Th>
          </Table.Tr></Table.Thead>
          <Table.Tbody>
            {q.data.kinds.map((k) => (
              <Table.Tr key={k.kind}>
                <Table.Td>
                  {t(`notifications.kind.${k.kind}`, { defaultValue: k.kind })}
                  {k.mandatory && <Text size="xs" c="dimmed">{t('notifications.mandatory')}</Text>}
                </Table.Td>
                {(['in_app', 'email'] as const).map((ch) => (
                  <Table.Td key={ch} ta="center">
                    <Checkbox disabled={k.mandatory} checked={k[ch]} style={{ display: 'inline-flex' }}
                      aria-label={`${t(`notifications.kind.${k.kind}`, { defaultValue: k.kind })} — ${t(ch === 'in_app' ? 'notifications.inApp' : 'notifications.email')}`}
                      onChange={(e) => save.mutate({ kinds: [{ ...k, [ch]: e.currentTarget.checked }] })} />
                  </Table.Td>
                ))}
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Stack>
    </Card>
  )
}
