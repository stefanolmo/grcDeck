import { Button, Group, Pagination, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconPlus, IconSearch } from '@tabler/icons-react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Entity, type EntityMeta, type Page } from '../../api'
import { EntityDrawer } from './EntityDrawer'

const PAGE_SIZE = 25

export function EntityPage({ meta }: { meta: EntityMeta }) {
  const { t, i18n } = useTranslation()
  const [search, setSearch] = useState('')
  const [debounced] = useDebouncedValue(search, 300)
  const [page, setPage] = useState(1)
  const [open, setOpen] = useState<string | null>(null)

  const list = useQuery({
    queryKey: ['entities', meta.key, debounced, page],
    placeholderData: keepPreviousData,
    queryFn: () =>
      api<Page<Entity>>(`${meta.path}/?page_size=${PAGE_SIZE}&page=${page}&search=${encodeURIComponent(debounced)}`),
  })
  const rows = list.data?.results ?? []
  const pages = Math.max(1, Math.ceil((list.data?.count ?? 0) / PAGE_SIZE))

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={3}>{t(`entities.${meta.key}`)}</Title>
        {meta.permissions.includes('create') && (
          <Button leftSection={<IconPlus size={16} />} onClick={() => setOpen('new')}>
            {t('entity.new', { name: t(`entityOne.${meta.key}`) })}
          </Button>
        )}
      </Group>
      <TextInput leftSection={<IconSearch size={16} />} placeholder={t('entity.search')} maw={360}
        value={search} onChange={(e) => { setSearch(e.currentTarget.value); setPage(1) }} />
      <Table.ScrollContainer minWidth={600}>
        <Table highlightOnHover verticalSpacing="xs">
          <Table.Thead>
            <Table.Tr>
              <Table.Th w={70}>#</Table.Th>
              <Table.Th>{t('entity.name')}</Table.Th>
              <Table.Th>{t('entity.responsible')}</Table.Th>
              <Table.Th>{t('entity.updated')}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {rows.map((e) => (
              <Table.Tr key={e.id} onClick={() => setOpen(e.id)} style={{ cursor: 'pointer' }}>
                <Table.Td>{e.incremental_id}</Table.Td>
                <Table.Td fw={500}>{e.name}</Table.Td>
                <Table.Td>{e.responsible_users.map((u) => u.full_name).join(', ')}</Table.Td>
                <Table.Td><Text size="sm">{new Date(e.updated_at).toLocaleDateString(i18n.resolvedLanguage)}</Text></Table.Td>
              </Table.Tr>
            ))}
            {!list.isLoading && rows.length === 0 && (
              <Table.Tr><Table.Td colSpan={4}><Text c="dimmed" ta="center" py="md">{t('entity.empty')}</Text></Table.Td></Table.Tr>
            )}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {pages > 1 && <Pagination value={page} onChange={setPage} total={pages} />}
      {open && <EntityDrawer key={open} meta={meta} id={open} onClose={() => setOpen(null)} />}
    </Stack>
  )
}
