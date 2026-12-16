import { Alert, Badge, Button, Checkbox, Group, Modal, PasswordInput, Select, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Page, type User } from '../api'
import { errorMessage } from '../errors'

interface RoleItem { key: string; name: string; is_system: boolean }

export function AdminUsers() {
  const { t, i18n } = useTranslation()
  const qc = useQueryClient()
  const [opened, { open, close }] = useDisclosure()
  const users = useQuery({ queryKey: ['users'], queryFn: () => api<Page<User>>('/users/') })
  const roles = useQuery({ queryKey: ['roles'], queryFn: () => api<{ roles: RoleItem[] }>('/roles/') })

  const patch = useMutation({
    mutationFn: (v: { id: string; body: Partial<User> }) => api(`/users/${v.id}/`, { method: 'PATCH', body: v.body }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['users'] })
      notifications.show({ color: 'green', message: t('admin.updated') })
    },
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })

  const roleOptions = (roles.data?.roles ?? []).map((r) => ({ value: r.key, label: r.is_system ? t(`roles.${r.key}`) : r.name }))
  const fmt = (iso: string | null) =>
    iso ? new Date(iso).toLocaleString(i18n.resolvedLanguage) : t('admin.never')

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={3}>{t('admin.usersTitle')}</Title>
        <Button onClick={open}>{t('admin.newUser')}</Button>
      </Group>
      <Table.ScrollContainer minWidth={700}>
        <Table highlightOnHover verticalSpacing="xs">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('admin.email')}</Table.Th>
              <Table.Th>{t('admin.name')}</Table.Th>
              <Table.Th w={190}>{t('profile.role')}</Table.Th>
              <Table.Th>{t('profile.authSource')}</Table.Th>
              <Table.Th>{t('admin.lastLogin')}</Table.Th>
              <Table.Th>{t('admin.active')}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {users.data?.results.map((u) => (
              <Table.Tr key={u.id}>
                <Table.Td>{u.email}</Table.Td>
                <Table.Td>{u.full_name === u.email ? '' : u.full_name}</Table.Td>
                <Table.Td>
                  <Select size="xs" data={roleOptions} value={u.role} allowDeselect={false}
                    onChange={(role) => role && patch.mutate({ id: u.id, body: { role } })} />
                </Table.Td>
                <Table.Td><Badge variant="outline" color="gray">{t(`authSource.${u.auth_source}`)}</Badge></Table.Td>
                <Table.Td><Text size="sm">{fmt(u.last_login)}</Text></Table.Td>
                <Table.Td>
                  <Checkbox checked={u.is_active} aria-label={t('admin.active')}
                    onChange={(e) => patch.mutate({ id: u.id, body: { is_active: e.currentTarget.checked } })} />
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      <NewUserModal opened={opened} onClose={close} roleOptions={roleOptions} />
    </Stack>
  )
}

function NewUserModal({ opened, onClose, roleOptions }: {
  opened: boolean
  onClose: () => void
  roleOptions: { value: string; label: string }[]
}) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<string>('viewer')
  const [source, setSource] = useState<string>('local')
  const [password, setPassword] = useState('')

  const create = useMutation({
    mutationFn: () =>
      api('/users/', {
        method: 'POST',
        body: { email, role, auth_source: source, ...(source === 'local' ? { password } : {}) },
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['users'] })
      notifications.show({ color: 'green', message: t('admin.created') })
      setEmail(''); setPassword(''); setRole('viewer'); setSource('local')
      onClose()
    },
  })

  return (
    <Modal opened={opened} onClose={onClose} title={t('admin.newUser')}>
      <form onSubmit={(e: FormEvent) => { e.preventDefault(); create.mutate() }}>
        <Stack gap="sm">
          <TextInput label={t('admin.email')} type="email" required value={email}
            onChange={(e) => setEmail(e.currentTarget.value)} />
          <Select label={t('profile.role')} data={roleOptions} value={role} allowDeselect={false}
            onChange={(v) => v && setRole(v)} />
          <Select label={t('profile.authSource')} allowDeselect={false} value={source}
            data={[{ value: 'local', label: t('authSource.local') }, { value: 'entra', label: t('authSource.entra') }]}
            onChange={(v) => v && setSource(v)} />
          {source === 'local' ? (
            <PasswordInput label={t('admin.initialPassword')} required minLength={12} autoComplete="new-password"
              value={password} onChange={(e) => setPassword(e.currentTarget.value)} />
          ) : (
            <Text size="sm" c="dimmed">{t('admin.ssoNote')}</Text>
          )}
          {create.isError && <Alert color="red">{errorMessage(t, create.error)}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>{t('common.cancel')}</Button>
            <Button type="submit" loading={create.isPending}>{t('admin.create')}</Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  )
}
