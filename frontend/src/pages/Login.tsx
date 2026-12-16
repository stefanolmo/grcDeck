import { Alert, Anchor, Button, Center, Divider, Paper, PasswordInput, Stack, Text, TextInput, Title } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { Navigate, useLocation, useSearchParams } from 'react-router-dom'
import { api, type AuthConfig } from '../api'
import { useAuth } from '../auth'
import { LanguageSwitch } from '../components/LanguageSwitch'
import { errorMessage } from '../errors'

export function Login() {
  const { t } = useTranslation()
  const { user, login } = useAuth()
  const [params] = useSearchParams()
  const location = useLocation()
  const from = (location.state as { from?: string } | null)?.from ?? '/'
  const cfg = useQuery({ queryKey: ['auth-config'], queryFn: () => api<AuthConfig>('/auth/config') })
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (user) return <Navigate to={from} replace />

  const ssoError = params.get('error')
  const shownError = error ?? (ssoError ? t(`errors.${ssoError}`, { defaultValue: t('errors.unknown_error') }) : null)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await login(email, password)
    } catch (err) {
      setError(errorMessage(t, err))
    } finally {
      setBusy(false)
    }
  }

  const c = cfg.data
  return (
    <Center mih="100vh" p="md" bg="gray.0">
      <Paper w={400} maw="100%" p="xl" radius="md" withBorder shadow="sm">
        <Stack gap="md">
          <div>
            <Title order={2}>{t('app.name')}</Title>
            <Text c="dimmed" size="sm">{t('app.tagline')}</Text>
          </div>
          {shownError && <Alert color="red" role="alert">{shownError}</Alert>}
          {c && !c.local_enabled && !c.entra_enabled && <Alert color="yellow">{t('login.noMethods')}</Alert>}
          {c?.entra_enabled && (
            <Button
              component="a"
              href={`/api/auth/entra/login?next=${encodeURIComponent(from)}`}
              variant="default"
              size="md"
            >
              {t('login.entra')}
            </Button>
          )}
          {c?.entra_enabled && c.local_enabled && <Divider label={t('login.or')} labelPosition="center" />}
          {c?.local_enabled && (
            <form onSubmit={onSubmit}>
              <Stack gap="sm">
                <TextInput
                  label={t('login.email')}
                  type="email"
                  autoComplete="username"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.currentTarget.value)}
                />
                <PasswordInput
                  label={t('login.password')}
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.currentTarget.value)}
                />
                <Button type="submit" loading={busy} size="md">{t('login.submit')}</Button>
              </Stack>
            </form>
          )}
          <Center><LanguageSwitch /></Center>
          {import.meta.env.DEV && <Anchor href="/django-admin/" size="xs" ta="center">Django admin</Anchor>}
        </Stack>
      </Paper>
    </Center>
  )
}
