import { ActionIcon, Alert, Button, Checkbox, Group, Modal, Pagination, PasswordInput, Select, Stack, Table, Text, TextInput, Title, Tooltip } from '@mantine/core'
import { useDebouncedValue, useDisclosure } from '@mantine/hooks'
import { notifications } from '@mantine/notifications'
import { IconSearch, IconTrash } from '@tabler/icons-react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Page, type User } from '../api'
import { useAuth } from '../auth'
import { errorMessage } from '../errors'
import { StatusChip } from '../components/ui/StatusChip'

interface RoleItem { key: string; name: string; is_system: boolean }
const PAGE_SIZE = 50 // pari alla paginazione del backend

export function AdminUsers() {
  const { t, i18n } = useTranslation()
  const qc = useQueryClient()
  const { user: me } = useAuth()
  const [opened, { open, close }] = useDisclosure()
  const [search, setSearch] = useState('')
  const [debounced] = useDebouncedValue(search, 300)
  const [page, setPage] = useState(1)
  const [toDelete, setToDelete] = useState<User | null>(null)
  const users = useQuery({
    queryKey: ['users', debounced, page],
    placeholderData: keepPreviousData,
    queryFn: () => api<Page<User>>(`/users/?page=${page}&search=${encodeURIComponent(debounced)}`),
  })
  const roles = useQuery({ queryKey: ['roles'], queryFn: () => api<{ roles: RoleItem[] }>('/roles/') })

  const patch = useMutation({
    mutationFn: (v: { id: string; body: Partial<User> }) => api(`/users/${v.id}/`, { method: 'PATCH', body: v.body }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['users'] })
      notifications.show({ color: 'green', message: t('admin.updated') })
    },
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })
  const del = useMutation({
    mutationFn: (u: User) => api(`/users/${u.id}/`, { method: 'DELETE' }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['users'] })
      notifications.show({ color: 'green', message: t('admin.deleted') })
      setToDelete(null)
    },
    onError: (e) => {
      setToDelete(null)
      notifications.show({ color: 'red', message: errorMessage(t, e) })
    },
  })

  const roleOptions = (roles.data?.roles ?? []).map((r) => ({ value: r.key, label: r.is_system ? t(`roles.${r.key}`) : r.name }))
  const fmt = (iso: string | null) =>
    iso ? new Date(iso).toLocaleString(i18n.resolvedLanguage) : t('admin.never')
  const pages = Math.max(1, Math.ceil((users.data?.count ?? 0) / PAGE_SIZE))

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={3}>{t('admin.usersTitle')}</Title>
        <Button onClick={open}>{t('admin.newUser')}</Button>
      </Group>
      <TextInput leftSection={<IconSearch size={16} />} placeholder={t('admin.searchUsers')} maw={360}
        value={search} onChange={(e) => { setSearch(e.currentTarget.value); setPage(1) }} />
      <Table.ScrollContainer minWidth={760} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
        <Table highlightOnHover verticalSpacing="xs">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('admin.email')}</Table.Th>
              <Table.Th>{t('admin.name')}</Table.Th>
              <Table.Th w={190}>{t('profile.role')}</Table.Th>
              <Table.Th>{t('profile.authSource')}</Table.Th>
              <Table.Th>{t('admin.lastLogin')}</Table.Th>
              <Table.Th>{t('admin.active')}</Table.Th>
              <Table.Th w={50} />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {users.data?.results.map((u) => {
              const self = u.id === me?.id
              return (
                <Table.Tr key={u.id} data-inactive={u.is_active ? undefined : ''}>
                  <Table.Td>
                    {u.email} {self && <StatusChip tone="info" size="sm">{t('admin.you')}</StatusChip>}
                    {!u.is_active && <> <StatusChip tone="neutral" size="sm">{t('admin.disabled')}</StatusChip></>}
                  </Table.Td>
                  <Table.Td>{`${u.first_name} ${u.last_name}`.trim()}</Table.Td>
                  <Table.Td>
                    <Select size="xs" data={roleOptions} value={u.role} allowDeselect={false}
                      aria-label={`${t('profile.role')} ${u.email}`}
                      onChange={(role) => role && patch.mutate({ id: u.id, body: { role } })} />
                  </Table.Td>
                  <Table.Td><StatusChip tone={u.auth_source === 'entra' ? 'info' : 'neutral'} size="sm">{t(`authSource.${u.auth_source}`)}</StatusChip></Table.Td>
                  <Table.Td><Text size="sm">{fmt(u.last_login)}</Text></Table.Td>
                  <Table.Td>
                    <Tooltip label={t('admin.selfProtected')} disabled={!self}>
                      <span style={{ display: 'inline-flex' }}>
                        <Checkbox checked={u.is_active} aria-label={`${t('admin.active')} ${u.email}`} disabled={self}
                          onChange={(e) => patch.mutate({ id: u.id, body: { is_active: e.currentTarget.checked } })} />
                      </span>
                    </Tooltip>
                  </Table.Td>
                  <Table.Td>
                    {!self && (
                      <Tooltip label={t('admin.deleteUser')}>
                        <ActionIcon color="red" variant="subtle" aria-label={`${t('admin.deleteUser')} ${u.email}`}
                          onClick={() => setToDelete(u)}>
                          <IconTrash size={16} />
                        </ActionIcon>
                      </Tooltip>
                    )}
                  </Table.Td>
                </Table.Tr>
              )
            })}
            {users.data?.results.length === 0 && (
              <Table.Tr><Table.Td colSpan={7}><Text c="dimmed" ta="center" py="md">{t('entity.empty')}</Text></Table.Td></Table.Tr>
            )}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {pages > 1 && <Pagination value={page} onChange={setPage} total={pages} />}
      <NewUserModal opened={opened} onClose={close} roleOptions={roleOptions} />
      <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened={!!toDelete} onClose={() => setToDelete(null)} title={t('admin.deleteUser')} centered>
        <Stack gap="sm">
          <Text size="sm" fw={600}>{toDelete?.email}</Text>
          <Text size="sm">{t('admin.deleteUserConfirm')}</Text>
          <Text size="sm" c="dimmed">{t('admin.deleteUserHint')}</Text>
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setToDelete(null)}>{t('common.cancel')}</Button>
            <Button color="red" loading={del.isPending} onClick={() => toDelete && del.mutate(toDelete)}>{t('entity.delete')}</Button>
          </Group>
        </Stack>
      </Modal>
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
    <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened={opened} onClose={onClose} title={t('admin.newUser')}>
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
