import { Alert, Button, Checkbox, Group, Modal, NumberInput, Select, Stack, Switch, Table, Text, TextInput, Textarea } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconPlus } from '@tabler/icons-react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { useCatalog, type CatalogField, type CatalogItem } from '../../catalogs'
import { ImportExportMenu } from '../../components/ImportExport'
import { errorMessage } from '../../errors'
import { useLabel } from '../../meta'

const KEYS = [
  'probability_scale', 'impact_scale', 'risk_bands', 'acceptance_threshold', 'context_factors', 'homogeneous_groups',
  'regulatory_qualifications', 'system_types', 'operation_types', 'treatment_options', 'requirement_status_weights',
  'document_types', 'policy_areas', 'action_types', 'assessment_types', 'action_priorities', 'bia_scale', 'bia_impact_map', 'nis_categorization',
  'unavailability_bands', 'rto_criticality', 'relevance_categories', 'mitigation_levels', 'nis_macro_areas', 'specific_regulations',
  'regulatory_qualifications', 'regulatory_qualification_criteria', 'continuity_plan_types', 'continuity_test_types',
]

export function CatalogsAdmin() {
  const { t } = useTranslation()
  const label = useLabel()
  const qc = useQueryClient()
  const [key, setKey] = useState(KEYS[0])
  const cat = useCatalog(key, false)
  const [editing, setEditing] = useState<CatalogItem | 'new' | null>(null)
  const refresh = () => { void qc.invalidateQueries({ queryKey: ['catalog'] }) }
  const toggle = useMutation({
    mutationFn: (i: CatalogItem) => api(`/catalogs/${key}/${i.id}/`, { method: 'PATCH', body: { is_active: !i.is_active, version: i.version } }),
    onSuccess: refresh,
    onError: (e) => notifications.show({ color: 'red', message: errorMessage(t, e) }),
  })
  const fields = cat.data?.fields ?? []
  const cell = (i: CatalogItem, f: CatalogField) => {
    const v = i.data[f.name]
    if (v === null || v === undefined || v === '') return '—'
    if (f.type === 'bool') return v ? t('common.yes') : t('common.no')
    if (f.type === 'catalog') return String(v)
    return String(v)
  }
  return (
    <Stack>
      <Group justify="space-between" align="flex-end">
        <Select label={t('admin.catalog')} allowDeselect={false} searchable value={key} onChange={(v) => v && setKey(v)}
          data={KEYS.map((k) => ({ value: k, label: t(`catalogs.${k}.title`) }))} w={340} />
        <Group gap="sm">
          <ImportExportMenu profile={`catalog:${key}`} canImport canExport onImported={refresh} />
          {!cat.data?.single && <Button leftSection={<IconPlus size={16} />} onClick={() => setEditing('new')}>{t('admin.newCatalogItem')}</Button>}
        </Group>
      </Group>
      <Text size="sm" c="dimmed">{t(`catalogs.${key}.help`)}</Text>
      <Table.ScrollContainer minWidth={640} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
        <Table verticalSpacing="xs" highlightOnHover>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('admin.catalogCode')}</Table.Th><Table.Th>{t('admin.catalogLabel')}</Table.Th>
              {fields.map((f) => <Table.Th key={f.name}>{t(`catalogs.field.${f.name}`, { defaultValue: f.name })}</Table.Th>)}
              <Table.Th>{t('admin.active')}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {cat.data?.items.map((i) => (
              <Table.Tr key={i.id} style={{ cursor: 'pointer' }} onClick={() => setEditing(i)}>
                <Table.Td><Text span ff="monospace" size="sm">{i.code}</Text></Table.Td>
                <Table.Td>{label(i.labels, i.code)}</Table.Td>
                {fields.map((f) => <Table.Td key={f.name}>{cell(i, f)}</Table.Td>)}
                <Table.Td onClick={(e) => e.stopPropagation()}>
                  <Switch checked={i.is_active} disabled={cat.data?.single} aria-label={`${i.code} ${t('admin.active')}`} onChange={() => toggle.mutate(i)} />
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {editing && cat.data && <ItemModal catalog={key} fields={fields} item={editing === 'new' ? null : editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); refresh() }} />}
    </Stack>
  )
}

function ItemModal({ catalog, fields, item, onClose, onSaved }: {
  catalog: string; fields: CatalogField[]; item: CatalogItem | null; onClose: () => void; onSaved: () => void
}) {
  const { t } = useTranslation()
  const [code, setCode] = useState(item?.code ?? '')
  const [it, setIt] = useState(item?.labels.it ?? '')
  const [en, setEn] = useState(item?.labels.en ?? '')
  const [description, setDescription] = useState(item?.description ?? '')
  const [data, setData] = useState<Record<string, unknown>>(item?.data ?? {})
  const [error, setError] = useState<string | null>(null)
  useEffect(() => setError(null), [code, it, en, data])
  const save = useMutation({
    mutationFn: () => {
      const body = { code, labels: { it, en }, description, data }
      return item
        ? api(`/catalogs/${catalog}/${item.id}/`, { method: 'PATCH', body: { ...body, code: undefined, version: item.version } })
        : api(`/catalogs/${catalog}/`, { method: 'POST', body })
    },
    onSuccess: onSaved,
    onError: (e) => setError(errorMessage(t, e)),
  })
  return (
    <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened onClose={onClose} title={item ? item.code : t('admin.newCatalogItem')} centered>
      <form onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
        <Stack gap="sm">
          <TextInput label={t('admin.catalogCode')} description={item ? t('admin.catalogCodeLocked') : undefined} required disabled={!!item}
            value={code} onChange={(e) => setCode(e.currentTarget.value)} />
          <TextInput label={t('admin.catalogLabelIt')} value={it} onChange={(e) => setIt(e.currentTarget.value)} />
          <TextInput label={t('admin.catalogLabelEn')} value={en} onChange={(e) => setEn(e.currentTarget.value)} />
          <Textarea label={t('entity.description')} autosize minRows={2} value={description} onChange={(e) => setDescription(e.currentTarget.value)} />
          {fields.map((f) => <DataField key={f.name} f={f} value={data[f.name]} onChange={(v) => setData((d) => ({ ...d, [f.name]: v }))} />)}
          {error && <Alert color="red" role="alert">{error}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>{t('common.cancel')}</Button>
            <Button type="submit" loading={save.isPending}>{t('common.save')}</Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  )
}

function DataField({ f, value, onChange }: { f: CatalogField; value: unknown; onChange: (v: unknown) => void }) {
  const { t } = useTranslation()
  const label = t(`catalogs.field.${f.name}`, { defaultValue: f.name })
  const ref = useCatalog(f.type === 'catalog' ? f.ref : null)
  const lab = useLabel()
  if (f.type === 'int' || f.type === 'number')
    return <NumberInput label={label} required={f.required} allowDecimal={f.type === 'number'} value={(value as number) ?? ''} onChange={(v) => onChange(v === '' ? null : v)} />
  if (f.type === 'bool') return <Checkbox label={label} checked={!!value} onChange={(e) => onChange(e.currentTarget.checked)} />
  if (f.type === 'enum')
    return <Select label={label} required={f.required} clearable={!f.required} value={(value as string) ?? null} onChange={onChange}
      data={f.choices.map((c) => ({ value: c, label: t(`catalogs.choice.${c}`, { defaultValue: c }) }))} />
  if (f.type === 'catalog')
    return <Select label={label} required={f.required} clearable={!f.required} value={(value as string) ?? null} onChange={onChange}
      data={(ref.data?.items ?? []).map((i) => ({ value: i.code, label: lab(i.labels, i.code) }))} />
  return <TextInput label={label} required={f.required} value={(value as string) ?? ''} onChange={(e) => onChange(e.currentTarget.value)} />
}
