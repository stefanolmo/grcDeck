import { MultiSelect } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api, type ConnMeta, type Entity, type EntityMeta, type Page } from '../../api'
import { useLabel } from '../../meta'

interface Props {
  conn: ConnMeta
  target: EntityMeta | undefined
  value: string[]
  onChange: (ids: string[]) => void
  disabled?: boolean
  excludeId?: string
}

const opt = (e: Entity) => ({ value: e.id, label: `#${e.incremental_id} ${e.name}` })

/** Selettore degli elementi collegati: ricerca lato server + nomi degli elementi già selezionati. */
export function ConnectionSelect({ conn, target, value, onChange, disabled, excludeId }: Props) {
  const label = useLabel()
  const [search, setSearch] = useState('')
  const [debounced] = useDebouncedValue(search, 250)
  const path = target?.path
  const found = useQuery({
    queryKey: ['conn-search', path, debounced],
    enabled: !!path,
    queryFn: () => api<Page<Entity>>(`${path}/?page_size=50&search=${encodeURIComponent(debounced)}`),
  })
  const selected = useQuery({
    queryKey: ['conn-selected', path, [...value].sort().join(',')],
    enabled: !!path && value.length > 0,
    queryFn: () => api<Page<Entity>>(`${path}/?page_size=200&ids=${value.join(',')}`),
  })
  const byId = new Map<string, { value: string; label: string }>()
  for (const e of [...(selected.data?.results ?? []), ...(found.data?.results ?? [])]) {
    if (e.id !== excludeId) byId.set(e.id, opt(e))
  }
  for (const id of value) if (!byId.has(id)) byId.set(id, { value: id, label: id.slice(0, 8) })
  return (
    <MultiSelect
      label={label(conn.labels, conn.key)}
      searchable
      clearable
      disabled={disabled || !target}
      data={[...byId.values()]}
      value={value}
      onChange={onChange}
      onSearchChange={setSearch}
      filter={({ options }) => options}
      nothingFoundMessage="—"
    />
  )
}
