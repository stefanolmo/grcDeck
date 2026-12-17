import { Alert, Button, Checkbox, Group, Modal, Select, Stack, Switch, Table, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconPlus } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Labels } from '../../api'
import { errorMessage } from '../../errors'
import { StatusChip } from '../../components/ui/StatusChip'
import { useLabel, useMeta } from '../../meta'

interface Def {
  id: number; name: string; from_type: string; to_type: string
  forward_labels: Labels; reverse_labels: Labels; hierarchical: boolean; is_system: boolean; is_active: boolean
}

export function ConnectionsAdmin() {
  const { t } = useTranslation()
  const label = useLabel()
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const defs = useQuery({ queryKey: ['connection-defs'], queryFn: () => api<Def[]>('/connection-definitions/') })
  const refresh = () => { void qc.invalidateQueries({ queryKey: ['connection-defs'] }); void qc.invalidateQueries({ queryKey: ['meta'] }) }
  const toggle = useMutation({
    mutationFn: (d: Def) => api(`/connection-definitions/${d.id}/`, { method: 'PATCH', body: { is_active: !d.is_active } }),
    onSuccess: refresh,
  })
  const del = useMutation({
    mutationFn: (d: Def) => api(`/connection-definitions/${d.id}/`, { method: 'DELETE' }),
    onSuccess: refresh,
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })
  const [toDelete, setToDelete] = useState<Def | null>(null)

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={3}>{t('admin.connectionsTitle')}</Title>
        <Button leftSection={<IconPlus size={16} />} onClick={() => setOpen(true)}>{t('admin.newConnection')}</Button>
      </Group>
      <Table verticalSpacing="xs">
        <Table.Thead><Table.Tr>
          <Table.Th>{t('admin.connection')}</Table.Th><Table.Th>{t('admin.fromTo')}</Table.Th>
          <Table.Th>{t('admin.active')}</Table.Th><Table.Th />
        </Table.Tr></Table.Thead>
        <Table.Tbody>
          {defs.data?.map((d) => (
            <Table.Tr key={d.id}>
              <Table.Td fw={500}>
                {label(d.forward_labels, d.name)} <Text span c="dimmed">/ {label(d.reverse_labels)}</Text>
                {d.is_system && <> <StatusChip tone="info" size="sm">{t('admin.system')}</StatusChip></>}
                {d.hierarchical && <> <StatusChip tone="neutral" size="sm">{t('admin.hierarchical')}</StatusChip></>}
              </Table.Td>
              <Table.Td>{t(`entities.${d.from_type}`)} → {t(`entities.${d.to_type}`)}</Table.Td>
              <Table.Td><Switch checked={d.is_active} aria-label={t('admin.active')} onChange={() => toggle.mutate(d)} /></Table.Td>
              <Table.Td>{!d.is_system && <Button size="xs" color="red" variant="subtle" onClick={() => setToDelete(d)}>{t('entity.delete')}</Button>}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
      {open && <NewConnection onClose={() => { setOpen(false); refresh() }} />}
      <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened={!!toDelete} onClose={() => setToDelete(null)} title={t('entity.delete')} centered>
        <Text size="sm" mb="md">{t('admin.deleteConnectionConfirm')}</Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={() => setToDelete(null)}>{t('common.cancel')}</Button>
          <Button color="red" onClick={() => { if (toDelete) del.mutate(toDelete); setToDelete(null) }}>{t('entity.delete')}</Button>
        </Group>
      </Modal>
    </Stack>
  )
}

function NewConnection({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation()
  const meta = useMeta()
  const types = (meta.data ?? []).map((e) => ({ value: e.key, label: t(`entities.${e.key}`) }))
  const [from, setFrom] = useState<string | null>(null)
  const [to, setTo] = useState<string | null>(null)
  const [fIt, setFIt] = useState(''); const [fEn, setFEn] = useState('')
  const [rIt, setRIt] = useState(''); const [rEn, setREn] = useState('')
  const [hier, setHier] = useState(false)
  const create = useMutation({
    mutationFn: () => api('/connection-definitions/', {
      method: 'POST',
      body: { from_type: from, to_type: to, hierarchical: hier && from === to,
        forward_labels: { it: fIt, en: fEn }, reverse_labels: { it: rIt, en: rEn } },
    }),
    onSuccess: () => { notifications.show({ color: 'green', message: t('admin.saved') }); onClose() },
  })
  return (
    <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened onClose={onClose} title={t('admin.newConnection')} size="lg">
      <form onSubmit={(e) => { e.preventDefault(); create.mutate() }}>
        <Stack gap="sm">
          <Group grow>
            <Select label={t('admin.from')} required data={types} value={from} onChange={setFrom} />
            <Select label={t('admin.to')} required data={types} value={to} onChange={setTo} />
          </Group>
          <Text size="sm" c="dimmed">{t('admin.forwardHelp')}</Text>
          <Group grow>
            <TextInput label="IT" required value={fIt} onChange={(e) => setFIt(e.currentTarget.value)} />
            <TextInput label="EN" value={fEn} onChange={(e) => setFEn(e.currentTarget.value)} />
          </Group>
          <Text size="sm" c="dimmed">{t('admin.reverseHelp')}</Text>
          <Group grow>
            <TextInput label="IT" required value={rIt} onChange={(e) => setRIt(e.currentTarget.value)} />
            <TextInput label="EN" value={rEn} onChange={(e) => setREn(e.currentTarget.value)} />
          </Group>
          {from && from === to && <Checkbox label={t('admin.hierarchicalHelp')} checked={hier} onChange={(e) => setHier(e.currentTarget.checked)} />}
          {create.isError && <Alert color="red" role="alert">{errorMessage(t, create.error)}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>{t('common.cancel')}</Button>
            <Button type="submit" loading={create.isPending}>{t('common.create')}</Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  )
}
