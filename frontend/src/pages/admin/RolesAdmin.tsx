import { Alert, Button, Checkbox, Group, Modal, Select, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { errorMessage } from '../../errors'
import { StatusChip } from '../../components/ui/StatusChip'

interface RoleRow {
  key: string; name: string; description: string; is_system: boolean; users_count: number
  permissions: Record<string, string[]>
  scopes: Record<string, Record<string, string>>
}
interface RolesData {
  actions: string[]; scopes: string[]; resources: string[]; roles: RoleRow[]
  resource_actions: Record<string, string[]>; unit_resources: string[]
}

export function RolesAdmin() {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const data = useQuery({ queryKey: ['roles'], queryFn: () => api<RolesData>('/roles/') })
  const [sel, setSel] = useState<string>('viewer')
  const [perms, setPerms] = useState<Record<string, string[]>>({})
  const [scopes, setScopes] = useState<Record<string, Record<string, string>>>({})
  const [creating, setCreating] = useState(false)
  const role = data.data?.roles.find((r) => r.key === sel)

  useEffect(() => { if (role) { setPerms(role.permissions); setScopes(role.scopes) } }, [role])

  const roleName = (r: RoleRow) => (r.is_system ? t(`roles.${r.key}`) : r.name)
  const save = useMutation({
    mutationFn: () => api(`/roles/${sel}/permissions/`, { method: 'PUT', body: { permissions: perms, scopes } }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['roles'] })
      void qc.invalidateQueries({ queryKey: ['modules'] })
      void qc.invalidateQueries({ queryKey: ['meta'] })
      notifications.show({ color: 'green', message: t('admin.saved') })
    },
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })
  const del = useMutation({
    mutationFn: () => api(`/roles/${sel}/`, { method: 'DELETE' }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['roles'] }); setSel('viewer') },
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })

  if (!data.data || !role) return null
  const locked = role.key === 'admin'
  const toggle = (res: string, action: string, on: boolean) =>
    setPerms((p) => {
      const cur = new Set(p[res] ?? [])
      if (on) { cur.add(action); if (action !== 'view') cur.add('view') }
      else { cur.delete(action); if (action === 'view') cur.clear() }
      return { ...p, [res]: data.data!.actions.filter((a) => cur.has(a)) }
    })
  const setScope = (res: string, action: 'view' | 'edit', v: string) =>
    setScopes((p) => ({ ...p, [res]: { ...p[res], [action]: v } }))

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={3}>{t('admin.rolesTitle')}</Title>
        <Button variant="default" onClick={() => setCreating(true)}>{t('admin.newRole')}</Button>
      </Group>
      <Group align="flex-end">
        <Select label={t('profile.role')} allowDeselect={false} value={sel} onChange={(v) => v && setSel(v)}
          data={data.data.roles.map((r) => ({ value: r.key, label: roleName(r) }))} />
        <StatusChip tone={role.is_system ? 'info' : 'neutral'}>{role.is_system ? t('admin.system') : t('admin.custom')}</StatusChip>
        <Text size="sm" c="dimmed">{t('admin.usersCount', { count: role.users_count })}</Text>
      </Group>
      {locked && <Alert color="gray">{t('admin.adminLocked')}</Alert>}
      <Table.ScrollContainer minWidth={900} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
        <Table verticalSpacing="xs">
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('admin.resource')}</Table.Th>
              {data.data.actions.map((a) => <Table.Th key={a} ta="center">{t(`admin.action.${a}`)}</Table.Th>)}
              <Table.Th>{t('admin.scopeView')}</Table.Th>
              <Table.Th>{t('admin.scopeEdit')}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {data.data.resources.map((res) => (
              <Table.Tr key={res}>
                <Table.Td>{t(`entities.${res}`, { defaultValue: t(`modules.${res}`, { defaultValue: res }) })}</Table.Td>
                {data.data!.actions.map((a) => (
                  <Table.Td key={a} ta="center">
                    {data.data!.resource_actions[res].includes(a) && (
                      <Checkbox disabled={locked} checked={(perms[res] ?? []).includes(a)} aria-label={`${res} ${a}`}
                        onChange={(e) => toggle(res, a, e.currentTarget.checked)} style={{ display: 'inline-flex' }} />
                    )}
                  </Table.Td>
                ))}
                {(['view', 'edit'] as const).map((act) => (
                  <Table.Td key={act}>
                    <Select size="xs" w={190} allowDeselect={false} disabled={locked || !(perms[res] ?? []).includes(act)}
                      aria-label={`${res} ${t(act === 'view' ? 'admin.scopeView' : 'admin.scopeEdit')}`}
                      value={scopes[res]?.[act] ?? 'all'} onChange={(v) => v && setScope(res, act, v)}
                      data={data.data!.scopes.map((s) => ({ value: s, label: t(`admin.scope.${s}`) }))} />
                    {scopes[res]?.[act] === 'unit' && !data.data!.unit_resources.includes(res) && (
                      <Text size="xs" c="dimmed">{t('admin.scopeUnitUnsupported')}</Text>
                    )}
                  </Table.Td>
                ))}
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      <Group>
        {!locked && <Button loading={save.isPending} onClick={() => save.mutate()}>{t('common.save')}</Button>}
        {!role.is_system && <Button color="red" variant="subtle" loading={del.isPending} onClick={() => del.mutate()}>{t('admin.deleteRole')}</Button>}
      </Group>
      <NewRole opened={creating} onClose={() => setCreating(false)} onCreated={(k) => { setSel(k); setCreating(false) }} />
    </Stack>
  )
}

function NewRole({ opened, onClose, onCreated }: { opened: boolean; onClose: () => void; onCreated: (key: string) => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [key, setKey] = useState('')
  const [name, setName] = useState('')
  const create = useMutation({
    mutationFn: () => api<{ key: string }>('/roles/', { method: 'POST', body: { key, name } }),
    onSuccess: async (r) => { await qc.invalidateQueries({ queryKey: ['roles'] }); setKey(''); setName(''); onCreated(r.key) },
  })
  return (
    <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened={opened} onClose={onClose} title={t('admin.newRole')}>
      <form onSubmit={(e) => { e.preventDefault(); create.mutate() }}>
        <Stack gap="sm">
          <TextInput label={t('admin.roleName')} required value={name} onChange={(e) => setName(e.currentTarget.value)} />
          <TextInput label={t('admin.roleKey')} description={t('admin.roleKeyHelp')} required pattern="[a-z0-9][a-z0-9_-]*"
            value={key} onChange={(e) => setKey(e.currentTarget.value.toLowerCase())} />
          {create.isError && <Alert color="red">{errorMessage(t, create.error)}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>{t('common.cancel')}</Button>
            <Button type="submit" loading={create.isPending}>{t('common.create')}</Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  )
}
