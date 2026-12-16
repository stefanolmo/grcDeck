import { Accordion, Alert, Button, CopyButton, Divider, Group, List, PasswordInput, Select, Stack, Switch, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { errorMessage } from '../../errors'

interface AuthSettings {
  entra_enabled: boolean
  tenant_id: string
  client_id: string
  has_client_secret: boolean
  auto_provision: boolean
  default_role: string
  local_login_enabled: boolean
  redirect_uri: string
  admin_via_entra: boolean
}
interface RoleItem { key: string; name: string; is_system: boolean }

export function AccessAdmin() {
  const settings = useQuery({ queryKey: ['auth-settings'], queryFn: () => api<AuthSettings>('/admin/auth-settings') })
  const roles = useQuery({ queryKey: ['roles'], queryFn: () => api<{ roles: RoleItem[] }>('/roles/') })
  if (!settings.data) return null
  // key: il form riparte dai valori salvati dopo ogni salvataggio
  const key = JSON.stringify([settings.data, roles.data?.roles.length])
  return <AccessForm key={key} initial={settings.data} roles={roles.data?.roles ?? []} />
}

function AccessForm({ initial, roles }: { initial: AuthSettings; roles: RoleItem[] }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [entra, setEntra] = useState(initial.entra_enabled)
  const [tenant, setTenant] = useState(initial.tenant_id)
  const [client, setClient] = useState(initial.client_id)
  const [secret, setSecret] = useState('')
  const [auto, setAuto] = useState(initial.auto_provision)
  const [role, setRole] = useState(initial.default_role)
  const [local, setLocal] = useState(initial.local_login_enabled)
  const [verified, setVerified] = useState<'ok' | string | null>(null)

  const save = useMutation({
    mutationFn: () =>
      api<AuthSettings>('/admin/auth-settings', {
        method: 'PATCH',
        body: {
          entra_enabled: entra, tenant_id: tenant, client_id: client, auto_provision: auto,
          default_role: role, local_login_enabled: local, ...(secret ? { client_secret: secret } : {}),
        },
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['auth-settings'] })
      void qc.invalidateQueries({ queryKey: ['auth-config'] })
      notifications.show({ color: 'green', message: t('admin.saved') })
    },
  })
  const verify = useMutation({
    mutationFn: () => api('/admin/auth-settings/test', { method: 'POST', body: { tenant_id: tenant, client_id: client, ...(secret ? { client_secret: secret } : {}) } }),
    onSuccess: () => setVerified('ok'),
    onError: (e) => setVerified(errorMessage(t, e)),
  })

  const roleOptions = roles.map((r) => ({ value: r.key, label: r.is_system ? t(`roles.${r.key}`) : r.name }))

  return (
    <Stack maw={680}>
      <Title order={3}>{t('access.title')}</Title>

      <Switch label={t('access.entraEnabled')} checked={entra} onChange={(e) => setEntra(e.currentTarget.checked)} />
      <Stack gap="sm" style={{ opacity: entra ? 1 : 0.6 }}>
        <TextInput label={t('access.tenantId')} description={t('access.tenantHelp')} placeholder="00000000-0000-0000-0000-000000000000"
          value={tenant} onChange={(e) => { setTenant(e.currentTarget.value); setVerified(null) }} />
        <TextInput label={t('access.clientId')} placeholder="00000000-0000-0000-0000-000000000000"
          value={client} onChange={(e) => { setClient(e.currentTarget.value); setVerified(null) }} />
        <PasswordInput label={t('access.clientSecret')} autoComplete="new-password"
          description={initial.has_client_secret ? t('access.secretSaved') : t('access.secretHelp')}
          placeholder={initial.has_client_secret ? '••••••••••••' : ''}
          value={secret} onChange={(e) => { setSecret(e.currentTarget.value); setVerified(null) }} />
        <TextInput label={t('access.redirectUri')} description={t('access.redirectHelp')} readOnly value={initial.redirect_uri}
          rightSectionWidth={80}
          rightSection={<CopyButton value={initial.redirect_uri}>{({ copied, copy }) => <Button size="compact-xs" variant="light" onClick={copy}>{copied ? t('access.copied') : t('access.copy')}</Button>}</CopyButton>} />
        <Group>
          <Button variant="default" loading={verify.isPending} onClick={() => { save.reset(); verify.mutate() }}
            disabled={!tenant || !client || (!secret && !initial.has_client_secret)}>
            {t('access.verify')}
          </Button>
        </Group>
        {verified === 'ok' && <Alert color="green" role="status">{t('access.verifyOk')}</Alert>}
        {verified && verified !== 'ok' && <Alert color="red" role="alert">{verified}</Alert>}
      </Stack>

      <Switch label={t('access.autoProvision')} description={t('access.autoProvisionHelp')} checked={auto} onChange={(e) => setAuto(e.currentTarget.checked)} />
      <Select label={t('access.defaultRole')} allowDeselect={false} maw={300} data={roleOptions} value={role} onChange={(v) => v && setRole(v)} />

      <Divider />
      <Switch label={t('access.localEnabled')} checked={local} onChange={(e) => setLocal(e.currentTarget.checked)} />
      {!local && !initial.admin_via_entra && <Alert color="yellow">{t('access.lockoutWarning')}</Alert>}
      {!initial.admin_via_entra && local && <Text size="xs" c="dimmed">{t('access.lockoutHint')}</Text>}

      {save.isError && <Alert color="red" role="alert">{errorMessage(t, save.error)}</Alert>}
      <Group><Button loading={save.isPending} onClick={() => { setVerified(null); save.mutate() }}>{t('common.save')}</Button></Group>

      <Accordion variant="contained">
        <Accordion.Item value="howto">
          <Accordion.Control>{t('access.howto')}</Accordion.Control>
          <Accordion.Panel>
            <List type="ordered" size="sm" spacing={4}>
              <List.Item>{t('access.step1')}</List.Item>
              <List.Item>{t('access.step2')}</List.Item>
              <List.Item>{t('access.step3')}</List.Item>
              <List.Item>{t('access.step4')}</List.Item>
              <List.Item>{t('access.step5')}</List.Item>
            </List>
          </Accordion.Panel>
        </Accordion.Item>
      </Accordion>
    </Stack>
  )
}
