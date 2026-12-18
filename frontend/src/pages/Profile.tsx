import { Alert, Badge, Button, Card, Group, PasswordInput, Stack, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type User } from '../api'
import { useAuth } from '../auth'
import { NotificationPrefs } from '../components/NotificationPrefs'
import { errorMessage } from '../errors'

export function Profile() {
  const { t } = useTranslation()
  const { user, refresh } = useAuth()
  const [first, setFirst] = useState(user?.first_name ?? '')
  const [last, setLast] = useState(user?.last_name ?? '')
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')

  const saveProfile = useMutation({
    mutationFn: () => api<User>('/auth/me', { method: 'PATCH', body: { first_name: first, last_name: last } }),
    onSuccess: async () => {
      await refresh()
      notifications.show({ color: 'green', message: t('profile.saved') })
    },
  })
  const changePassword = useMutation({
    mutationFn: () =>
      api('/auth/password', { method: 'POST', body: { current_password: current, new_password: next } }),
    onSuccess: () => {
      setCurrent('')
      setNext('')
      notifications.show({ color: 'green', message: t('profile.passwordChanged') })
    },
  })
  if (!user) return null

  return (
    <Stack maw={640}>
      <Title order={2}>{t('profile.title')}</Title>
      <Card withBorder>
        <form onSubmit={(e: FormEvent) => { e.preventDefault(); saveProfile.mutate() }}>
          <Stack gap="sm">
            <Text size="sm" c="dimmed">{user.email}</Text>
            <Group gap="xs">
              <Badge variant="light">{t(`roles.${user.role}`, { defaultValue: user.role })}</Badge>
              <Badge variant="outline" color="gray">{t(`authSource.${user.auth_source}`)}</Badge>
            </Group>
            <TextInput label={t('profile.firstName')} value={first} onChange={(e) => setFirst(e.currentTarget.value)} />
            <TextInput label={t('profile.lastName')} value={last} onChange={(e) => setLast(e.currentTarget.value)} />
            {saveProfile.isError && <Alert color="red">{errorMessage(t, saveProfile.error)}</Alert>}
            <Group><Button type="submit" loading={saveProfile.isPending}>{t('common.save')}</Button></Group>
          </Stack>
        </form>
      </Card>

      <Card withBorder>
        <Title order={4} mb="sm">{t('profile.password')}</Title>
        {user.auth_source !== 'local' ? (
          <Text size="sm" c="dimmed">{t('profile.passwordManagedBySso')}</Text>
        ) : (
          <form onSubmit={(e: FormEvent) => { e.preventDefault(); changePassword.mutate() }}>
            <Stack gap="sm">
              <PasswordInput label={t('profile.currentPassword')} autoComplete="current-password" required
                value={current} onChange={(e) => setCurrent(e.currentTarget.value)} />
              <PasswordInput label={t('profile.newPassword')} autoComplete="new-password" required minLength={12}
                value={next} onChange={(e) => setNext(e.currentTarget.value)} />
              {changePassword.isError && <Alert color="red">{errorMessage(t, changePassword.error)}</Alert>}
              <Group><Button type="submit" loading={changePassword.isPending}>{t('common.save')}</Button></Group>
            </Stack>
          </form>
        )}
      </Card>
      <NotificationPrefs />
    </Stack>
  )
}
