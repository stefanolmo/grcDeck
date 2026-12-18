import { Button, Group, Pagination, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconInbox, IconPlus, IconSearch, IconSearchOff } from '@tabler/icons-react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { api, type Entity, type EntityMeta, type Page } from '../../api'
import { ImportExportMenu } from '../ImportExport'
import { EmptyState } from '../ui/EmptyState'
import { EntityDrawer } from './EntityDrawer'

const PAGE_SIZE = 25

export function EntityPage({ meta }: { meta: EntityMeta }) {
  const { t, i18n } = useTranslation()
  const [search, setSearch] = useState('')
  const [debounced] = useDebouncedValue(search, 300)
  const [page, setPage] = useState(1)
  // L'elemento aperto vive nell'URL (?open=<id>|new): si può condividere il link e «Indietro» chiude la scheda.
  const [params, setParams] = useSearchParams()
  const open = params.get('open')
  const setOpen = (v: string | null) =>
    setParams((p) => { const n = new URLSearchParams(p); if (v) n.set('open', v); else n.delete('open'); return n }, { replace: !v })

  const list = useQuery({
    queryKey: ['entities', meta.key, debounced, page],
    placeholderData: keepPreviousData,
    queryFn: () =>
      api<Page<Entity>>(`${meta.path}/?page_size=${PAGE_SIZE}&page=${page}&search=${encodeURIComponent(debounced)}`),
  })
  const rows = list.data?.results ?? []
  const pages = Math.max(1, Math.ceil((list.data?.count ?? 0) / PAGE_SIZE))
  const canCreate = meta.permissions.includes('create')
  const plural = t(`entities.${meta.key}`).toLowerCase()
  const searching = debounced.trim().length > 0
  const settled = !list.isLoading && !list.isPlaceholderData

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={3}>{t(`entities.${meta.key}`)}</Title>
        <Group gap="sm">
          <ImportExportMenu profile={`entity:${meta.key}`} canImport={meta.permissions.includes('import')} canExport={meta.permissions.includes('export')}
            onImported={() => void list.refetch()} />
          {canCreate && (
            <Button leftSection={<IconPlus size={16} />} onClick={() => setOpen('new')}>
              {t(`entityNew.${meta.key}`)}
            </Button>
          )}
        </Group>
      </Group>
      <TextInput leftSection={<IconSearch size={16} />} placeholder={t('entity.search')} aria-label={t('entity.search')} maw={360}
        value={search} onChange={(e) => { setSearch(e.currentTarget.value); setPage(1) }} />

      {rows.length > 0 && (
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
                  <Table.Td>{e.code}</Table.Td>
                  <Table.Td fw={500}>{e.name}</Table.Td>
                  <Table.Td>{e.responsible_users.map((u) => u.full_name).join(', ')}</Table.Td>
                  <Table.Td><Text size="sm">{new Date(e.updated_at).toLocaleDateString(i18n.resolvedLanguage)}</Text></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}

      {settled && rows.length === 0 && (searching ? (
        <EmptyState icon={<IconSearchOff size={22} stroke={1.6} />} title={t('entity.noResults', { q: debounced.trim() })}
          text={t('entity.noResultsText')}
          actions={[{ label: t('entity.clearSearch'), onClick: () => { setSearch(''); setPage(1) } }]} />
      ) : (
        <EmptyState icon={<IconInbox size={22} stroke={1.6} />} title={t('entity.emptyTitle', { name: plural })}
          text={canCreate ? t('entity.emptyText') : t('entity.emptyTextReadOnly')}
          actions={canCreate ? [{ label: t(`entityNew.${meta.key}`), onClick: () => setOpen('new'), primary: true }] : undefined} />
      ))}

      {pages > 1 && <Pagination value={page} onChange={setPage} total={pages} />}
      {open && <EntityDrawer key={open} meta={meta} id={open} onClose={() => setOpen(null)} />}
    </Stack>
  )
}

