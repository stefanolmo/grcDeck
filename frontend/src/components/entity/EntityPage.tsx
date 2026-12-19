import { Badge, Button, Group, Pagination, Select, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { IconInbox, IconPlus, IconSearch, IconSearchOff } from '@tabler/icons-react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { api, type Entity, type EntityMeta, type ModelFieldMeta, type Page } from '../../api'
import { ImportExportMenu } from '../ImportExport'
import { FieldValue, useFieldOptions } from './ModelFieldInput'
import { EmptyState } from '../ui/EmptyState'
import { EntityDrawer } from './EntityDrawer'

const PAGE_SIZE = 25
const URL_KEYS = ['assigned_to', 'responsible', 'unit_id', 'connected_to']

export function EntityPage({ meta, embedded = false, extraQuery = '', initialFields, onRowClick }: {
  meta: EntityMeta; embedded?: boolean; extraQuery?: string
  initialFields?: Record<string, unknown> // valori iniziali di un elemento nuovo (es. la campagna a cui appartiene)
  onRowClick?: (e: Entity) => void // al posto della scheda a lato (es. apre una pagina dedicata)
}) {
  const { t, i18n } = useTranslation()
  const [search, setSearch] = useState('')
  const [debounced] = useDebouncedValue(search, 300)
  const [page, setPage] = useState(1)
  // L'elemento aperto vive nell'URL (?open=<id>|new): si può condividere il link e «Indietro» chiude la scheda.
  const [params, setParams] = useSearchParams()
  const open = params.get('open')
  const setOpen = (v: string | null) =>
    setParams((p) => { const n = new URLSearchParams(p); if (v) n.set('open', v); else n.delete('open'); return n }, { replace: !v })

  // Filtri che arrivano dal link (es. dalla Dashboard): `f.<campo>[__in|__gte|__lte]`, `assigned_to`, `responsible`, `unit_id`, `connected_to`.
  const urlFilters = [...params.entries()].filter(([k]) => k.startsWith('f.') || URL_KEYS.includes(k))
  const urlQuery = urlFilters.map(([k, v]) => `&${k}=${encodeURIComponent(v)}`).join('')
  const clearUrlFilters = () => { setParams((p) => { const n = new URLSearchParams(p); urlFilters.forEach(([k]) => n.delete(k)); return n }, { replace: true }); setPage(1) }
  const [filters, setFilters] = useState<Record<string, string>>({})
  const filterQuery = Object.entries(filters).filter(([, v]) => v).map(([k, v]) => `&f.${k}=${encodeURIComponent(v)}`).join('')
  const listFields = meta.list_fields.map((n) => meta.fields.find((f) => f.name === n)).filter((f): f is ModelFieldMeta => !!f)
  const filterFields = meta.filter_fields.map((n) => meta.fields.find((f) => f.name === n)).filter((f): f is ModelFieldMeta => !!f)
  const list = useQuery({
    queryKey: ['entities', meta.key, debounced, page, filterQuery, extraQuery, urlQuery],
    placeholderData: keepPreviousData,
    queryFn: () =>
      api<Page<Entity>>(`${meta.path}/?page_size=${PAGE_SIZE}&page=${page}&search=${encodeURIComponent(debounced)}${filterQuery}${extraQuery}${urlQuery}`),
  })
  const rows = list.data?.results ?? []
  const pages = Math.max(1, Math.ceil((list.data?.count ?? 0) / PAGE_SIZE))
  const canCreate = meta.permissions.includes('create')
  const plural = t(`entities.${meta.key}`).toLowerCase()
  const searching = debounced.trim().length > 0
  const settled = !list.isLoading && !list.isPlaceholderData

  return (
    <Stack>
      {!embedded && <Group justify="space-between">
        <Stack gap={2}>
          <Title order={3}>{t(`entities.${meta.key}`)}</Title>
          {i18n.exists(`entityHelp.${meta.key}`) && <Text size="sm" c="dimmed" maw={760}>{t(`entityHelp.${meta.key}`)}</Text>}
        </Stack>
        <Group gap="sm">
          <ImportExportMenu profile={`entity:${meta.key}`} canImport={meta.permissions.includes('import')} canExport={meta.permissions.includes('export')}
            onImported={() => void list.refetch()} />
          {canCreate && (
            <Button leftSection={<IconPlus size={16} />} onClick={() => setOpen('new')}>
              {t(`entityNew.${meta.key}`)}
            </Button>
          )}
        </Group>
      </Group>}
      <Group gap="sm" align="flex-end">
        <TextInput leftSection={<IconSearch size={16} />} placeholder={t('entity.search')} aria-label={t('entity.search')} w={300}
          value={search} onChange={(e) => { setSearch(e.currentTarget.value); setPage(1) }} />
        {filterFields.map((f) => (
          <FilterSelect key={f.name} entity={meta.key} def={f} value={filters[f.name] ?? null}
            onChange={(v) => { setFilters((x) => ({ ...x, [f.name]: v ?? '' })); setPage(1) }} />
        ))}
      </Group>

      {urlFilters.length > 0 && (
        <Group gap="xs" role="status" aria-label={t('entity.urlFilters')}>
          <Text size="sm" c="dimmed">{t('entity.urlFilters')}:</Text>
          {urlFilters.map(([k, v]) => {
            const name = k.replace(/^f\./, '').split('__')[0]
            const known = k.startsWith('f.') ? t(`fields.${meta.key}.${name}`, { defaultValue: name }) : t(`entity.urlKey.${k}`, { defaultValue: k })
            return <Badge key={`${k}=${v}`} variant="light" color="grace" size="lg" radius="sm" tt="none">{known}{k.includes('__') ? ` (${k.split('__')[1]})` : ''}: {v}</Badge>
          })}
          <Button size="compact-xs" variant="subtle" onClick={clearUrlFilters}>{t('entity.clearUrlFilters')}</Button>
        </Group>
      )}

      {rows.length > 0 && (
        <Table.ScrollContainer minWidth={600} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
          <Table highlightOnHover verticalSpacing="xs">
            <Table.Thead>
              <Table.Tr>
                <Table.Th w={96}>#</Table.Th>
                <Table.Th>{t('entity.name')}</Table.Th>
                {listFields.map((f) => <Table.Th key={f.name}>{t(`fields.${meta.key}.${f.name}`, { defaultValue: f.name })}</Table.Th>)}
                <Table.Th>{t('entity.responsible')}</Table.Th>
                <Table.Th>{t('entity.updated')}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {rows.map((e) => (
                <Table.Tr key={e.id} onClick={() => (onRowClick ? onRowClick(e) : setOpen(e.id))} style={{ cursor: 'pointer' }}>
                  <Table.Td style={{ whiteSpace: 'nowrap' }}>{e.code}</Table.Td>
                  <Table.Td fw={500}>{e.name}</Table.Td>
                  {listFields.map((f) => <Table.Td key={f.name}><FieldValue entity={meta.key} def={f} value={e.fields?.[f.name]} /></Table.Td>)}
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

      {pages > 1 && <Pagination value={page} onChange={setPage} total={pages}
        getControlProps={(c) => ({ 'aria-label': t(`entity.page.${c}`) })}
        getItemProps={(n) => ({ 'aria-label': t('entity.page.goTo', { n }) })} />}
      {open && <EntityDrawer key={open} meta={meta} id={open} onClose={() => setOpen(null)} initialFields={open === 'new' ? initialFields : undefined} />}
    </Stack>
  )
}


function FilterSelect({ entity, def, value, onChange }: { entity: string; def: ModelFieldMeta; value: string | null; onChange: (v: string | null) => void }) {
  const { t } = useTranslation()
  const options = useFieldOptions(entity, def)
  const label = t(`fields.${entity}.${def.name}`, { defaultValue: def.name })
  return <Select label={label} placeholder={t('entity.filterAll')} clearable searchable data={options} value={value || null} onChange={onChange} w={200}
    clearButtonProps={{ 'aria-label': t('common.clear') }} />
}
