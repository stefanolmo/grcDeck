import { Anchor, Checkbox, FileInput, Group, MultiSelect, NumberInput, Select, Text, TextInput, Textarea } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, uploadFile, type Entity, type FileInfo, type ModelFieldMeta, type Page } from '../../api'
import { useMeta } from '../../meta'
import { useCatalogOptions } from '../../catalogs'
import { DateField } from '../DateField'
import { DateTimeField } from '../DateTimeField'
import { DurationField } from '../DurationField'
import { formatDuration } from '../../duration'
import { ContactsEditor, type Contact } from '../suppliers/ContactsEditor'

type Dir = { id: string; email: string; full_name: string }

/** Campo di modello (colonna tipizzata dichiarata dal modulo). Etichetta da `fields.<entità>.<nome>`. */
export function ModelFieldInput({ entity, def, value, disabled, onChange }: {
  entity: string
  def: ModelFieldMeta
  value: unknown
  disabled: boolean
  onChange: (v: unknown) => void
}) {
  const { t } = useTranslation()
  const label = t(`fields.${entity}.${def.name}`, { defaultValue: def.name })
  const locked = disabled || !def.editable
  const catalogOptions = useCatalogOptions(def.catalog)
  const directory = useQuery({ queryKey: ['directory'], queryFn: () => api<Dir[]>('/directory/users'), staleTime: 60_000, enabled: def.type === 'user' })
  const description = def.computed_by || !def.editable ? t('entity.computedField') : undefined

  switch (def.type) {
    case 'text':
      return <TextInput label={label} description={description} required={def.required} disabled={locked} value={(value as string) ?? ''}
        onChange={(e) => onChange(e.currentTarget.value)} />
    case 'long_text':
      return <Textarea label={label} description={description} required={def.required} disabled={locked} autosize minRows={2} value={(value as string) ?? ''}
        onChange={(e) => onChange(e.currentTarget.value)} />
    case 'number':
      if (def.unit === 'minutes') return <DurationField label={label} description={description} required={def.required} disabled={locked} value={(value as number) ?? null} onChange={onChange} />
      return <NumberInput label={label} description={description} required={def.required} disabled={locked} value={(value as number) ?? ''}
        onChange={(v) => onChange(v === '' ? null : v)} />
    case 'bool':
      return <Checkbox label={label} disabled={locked} checked={!!value} onChange={(e) => onChange(e.currentTarget.checked)} />
    case 'date':
      return <DateField label={label} description={description} required={def.required} disabled={locked} value={(value as string) ?? null} onChange={onChange} />
    case 'datetime':
      return <DateTimeField label={label} description={description} required={def.required} disabled={locked} value={(value as string) ?? null} onChange={onChange} />
    case 'select':
    case 'catalog': {
      const data = def.type === 'catalog' ? catalogOptions : def.choices.map((c) => ({ value: c, label: t(`fieldOptions.${entity}.${def.name}.${c}`, { defaultValue: t(`states.${entity}.${c}`, { defaultValue: c }) }) }))
      return <Select label={label} description={description} required={def.required} disabled={locked} clearable={!def.required} searchable
        data={data} value={(value as string) ?? null} onChange={(v) => onChange(v)} />
    }
    case 'multi_select':
    case 'multi_catalog': {
      const data = def.type === 'multi_catalog' ? catalogOptions : def.choices.map((c) => ({ value: c, label: t(`fieldOptions.${entity}.${def.name}.${c}`, { defaultValue: t(`states.${entity}.${c}`, { defaultValue: c }) }) }))
      return <MultiSelect label={label} description={description} required={def.required} disabled={locked} clearable searchable
        data={data} value={(value as string[]) ?? []} onChange={(v) => onChange(v)} />
    }
    case 'ref':
      return <RefField label={label} description={description} required={def.required} disabled={locked} entity={def.ref_entity ?? ''}
        value={(value as { id: string; name: string } | null) ?? null} onChange={onChange} />
    case 'text_list':
      return <Textarea label={label} description={description ?? t('entity.onePerLine')} required={def.required} disabled={locked} autosize minRows={3}
        value={((value as string[]) ?? []).join('\n')} onChange={(e) => onChange(e.currentTarget.value.split('\n'))} />
    case 'files':
      return <FilesField label={label} description={description} disabled={locked} value={(value as FileInfo[]) ?? []} onChange={onChange} />
    case 'json':
      if (def.name === 'supplier_contacts') return <ContactsEditor disabled={locked} value={(value as Contact[]) ?? []} onChange={onChange} />
      return null
    case 'user':
      return <Select label={label} description={description} required={def.required} disabled={locked} clearable searchable
        data={(directory.data ?? []).map((u) => ({ value: u.id, label: u.full_name === u.email ? u.email : `${u.full_name} (${u.email})` }))}
        value={(value as string) ?? null} onChange={(v) => onChange(v)} />
  }
}

/** Opzioni {value, label} di un campo di modello a scelta (catalogo o elenco statico). */
export function useFieldOptions(entity: string, def: ModelFieldMeta) {
  const { t } = useTranslation()
  const fromCatalog = useCatalogOptions(def.type === 'catalog' || def.type === 'multi_catalog' ? def.catalog : null)
  if (def.type === 'catalog' || def.type === 'multi_catalog') return fromCatalog
  return def.choices.map((c) => ({ value: c, label: t(`fieldOptions.${entity}.${def.name}.${c}`, { defaultValue: t(`states.${entity}.${c}`, { defaultValue: c }) }) }))
}

/** Valore di un campo di modello in forma leggibile (etichette dei cataloghi/opzioni, ecc.) per liste e riepiloghi. */
export function FieldValue({ entity, def, value }: { entity: string; def: ModelFieldMeta; value: unknown }) {
  const { t, i18n } = useTranslation()
  const options = useFieldOptions(entity, def)
  const directory = useQuery({ queryKey: ['directory'], queryFn: () => api<Dir[]>('/directory/users'), staleTime: 60_000, enabled: def.type === 'user' })
  if (value === null || value === undefined || value === '' || (Array.isArray(value) && value.length === 0)) return <>—</>
  const lab = (v: string) => options.find((o) => o.value === v)?.label ?? v
  if (Array.isArray(value)) return <>{value.map((v) => lab(String(v))).join(', ')}</>
  if (typeof value === 'boolean') return <>{value ? '✓' : '—'}</>
  if (def.unit === 'minutes' && typeof value === 'number') return <>{formatDuration(value, t)}</>
  if (def.type === 'ref') return <>{(value as { name: string }).name}</>
  if (def.type === 'text_list') return <>{(value as string[]).length}</>
  if (def.type === 'user') return <>{directory.data?.find((u) => u.id === value)?.full_name ?? '…'}</>
  if (def.type === 'datetime') return <>{new Date(String(value)).toLocaleString(i18n.resolvedLanguage)}</>
  if (def.type === 'date') return <>{new Date(`${String(value).slice(0, 10)}T00:00:00`).toLocaleDateString(i18n.resolvedLanguage)}</>
  if (def.type === 'files') return <>{(value as FileInfo[]).length}</>
  if (def.type === 'select' || def.type === 'catalog') return <>{lab(String(value))}</>
  return <>{String(value)}</>
}

function FilesField({ label, description, disabled, value, onChange }: {
  label: string; description?: string; disabled: boolean; value: FileInfo[]; onChange: (v: unknown) => void
}) {
  const { t } = useTranslation()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(false)
  return (
    <div>
      <FileInput label={label} description={description} placeholder={t('entity.addFile')} clearable={false} value={null} disabled={disabled || busy}
        onChange={async (f) => {
          if (!f) return
          setBusy(true); setError(false)
          try { onChange([...value, await uploadFile(f)]) } catch { setError(true) } finally { setBusy(false) }
        }} />
      {error && <Text size="xs" c="red" role="alert">{t('errors.unknown_error')}</Text>}
      {value.map((f) => (
        <Group key={f.id} gap="xs" mt={4}>
          <Anchor href={`/api/files/${f.id}/download`} size="sm">{f.name}</Anchor>
          <Text size="xs" c="dimmed">{Math.max(1, Math.round(f.size / 1024))} KB</Text>
          {!disabled && (
            <Anchor size="xs" c="red" component="button" type="button" onClick={() => onChange(value.filter((x) => x.id !== f.id))}>{t('entity.remove')}</Anchor>
          )}
        </Group>
      ))}
    </div>
  )
}

/** Riferimento a un'altra entità: ricerca per nome sul suo elenco. Il valore è {id, name}. */
function RefField({ label, description, required, disabled, entity, value, onChange }: {
  label: string; description?: string; required: boolean; disabled: boolean; entity: string
  value: { id: string; name: string } | null; onChange: (v: unknown) => void
}) {
  const meta = useMeta().data?.find((e) => e.key === entity)
  const [search, setSearch] = useState('')
  const list = useQuery({
    queryKey: ['ref-options', entity, search],
    enabled: !!meta,
    queryFn: () => api<Page<Entity>>(`${meta!.path}/?page_size=30&search=${encodeURIComponent(search)}`),
  })
  const data = new Map<string, string>()
  if (value) data.set(value.id, value.name)
  for (const e of list.data?.results ?? []) data.set(e.id, e.name)
  return (
    <Select label={label} description={description} required={required} disabled={disabled} clearable={!required} searchable
      data={[...data].map(([v, l]) => ({ value: v, label: l }))} value={value?.id ?? null} searchValue={search} onSearchChange={setSearch}
      filter={({ options }) => options}
      onChange={(v) => onChange(v ? { id: v, name: data.get(v) ?? '' } : null)} />
  )
}
