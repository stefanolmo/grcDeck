import { Checkbox, MultiSelect, NumberInput, Select, TextInput, Textarea } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api, type ModelFieldMeta } from '../../api'
import { useCatalogOptions } from '../../catalogs'
import { DateField } from '../DateField'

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
      return <NumberInput label={label} description={description} required={def.required} disabled={locked} value={(value as number) ?? ''}
        onChange={(v) => onChange(v === '' ? null : v)} />
    case 'bool':
      return <Checkbox label={label} disabled={locked} checked={!!value} onChange={(e) => onChange(e.currentTarget.checked)} />
    case 'date':
      return <DateField label={label} description={description} required={def.required} disabled={locked} value={(value as string) ?? null} onChange={onChange} />
    case 'select':
    case 'catalog': {
      const data = def.type === 'catalog' ? catalogOptions : def.choices.map((c) => ({ value: c, label: t(`fieldOptions.${entity}.${def.name}.${c}`, { defaultValue: c }) }))
      return <Select label={label} description={description} required={def.required} disabled={locked} clearable={!def.required} searchable
        data={data} value={(value as string) ?? null} onChange={(v) => onChange(v)} />
    }
    case 'multi_select':
    case 'multi_catalog': {
      const data = def.type === 'multi_catalog' ? catalogOptions : def.choices.map((c) => ({ value: c, label: t(`fieldOptions.${entity}.${def.name}.${c}`, { defaultValue: c }) }))
      return <MultiSelect label={label} description={description} required={def.required} disabled={locked} clearable searchable
        data={data} value={(value as string[]) ?? []} onChange={(v) => onChange(v)} />
    }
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
  return def.choices.map((c) => ({ value: c, label: t(`fieldOptions.${entity}.${def.name}.${c}`, { defaultValue: c }) }))
}

/** Valore di un campo di modello in forma leggibile (etichette dei cataloghi/opzioni, ecc.) per liste e riepiloghi. */
export function FieldValue({ entity, def, value }: { entity: string; def: ModelFieldMeta; value: unknown }) {
  const options = useFieldOptions(entity, def)
  if (value === null || value === undefined || value === '' || (Array.isArray(value) && value.length === 0)) return <>—</>
  const lab = (v: string) => options.find((o) => o.value === v)?.label ?? v
  if (Array.isArray(value)) return <>{value.map((v) => lab(String(v))).join(', ')}</>
  if (typeof value === 'boolean') return <>{value ? '✓' : '—'}</>
  if (def.type === 'select' || def.type === 'catalog') return <>{lab(String(value))}</>
  return <>{String(value)}</>
}
