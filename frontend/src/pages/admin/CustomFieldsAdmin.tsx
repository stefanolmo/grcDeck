import { ActionIcon, Alert, Button, Checkbox, Group, Modal, Select, Stack, Switch, Table, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconPlus, IconTrash } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type FieldOption, type FieldType, type Labels } from '../../api'
import { errorMessage } from '../../errors'
import { useLabel, useMeta } from '../../meta'
import { StatusChip, TONES, ToneDot, type Tone } from '../../components/ui/StatusChip'

interface Def {
  id: number; entity_type: string; name: string; labels: Labels; type: FieldType
  options: FieldOption[]; required: boolean; position: number; is_active: boolean
}
const TYPES: FieldType[] = ['text', 'long_text', 'number', 'date', 'checkbox', 'link', 'select', 'multi_select', 'file']

export function CustomFieldsAdmin() {
  const { t } = useTranslation()
  const label = useLabel()
  const qc = useQueryClient()
  const meta = useMeta()
  const entities = (meta.data ?? []).map((e) => e.key)
  const [entity, setEntity] = useState<string>('')
  const [editing, setEditing] = useState<Def | 'new' | null>(null)
  useEffect(() => { if (!entity && entities.length) setEntity(entities[0]) }, [entity, entities])

  // meta filtra per permessi di vista: per l'admin sono tutte le entità
  const defs = useQuery({ queryKey: ['custom-fields', entity], enabled: !!entity, queryFn: () => api<Def[]>(`/custom-fields/?entity_type=${entity}`) })
  const toggle = useMutation({
    mutationFn: (d: Def) => api(`/custom-fields/${d.id}/`, { method: 'PATCH', body: { is_active: !d.is_active } }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['custom-fields'] }); void qc.invalidateQueries({ queryKey: ['meta'] }) },
  })

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={3}>{t('admin.fieldsTitle')}</Title>
        <Button leftSection={<IconPlus size={16} />} onClick={() => setEditing('new')} disabled={!entity}>{t('admin.newField')}</Button>
      </Group>
      <Select label={t('admin.entityType')} allowDeselect={false} value={entity || null} onChange={(v) => v && setEntity(v)} maw={300}
        data={entities.map((k) => ({ value: k, label: t(`entities.${k}`) }))} />
      <Table verticalSpacing="xs">
        <Table.Thead><Table.Tr>
          <Table.Th>{t('admin.fieldLabel')}</Table.Th><Table.Th>{t('admin.fieldType')}</Table.Th>
          <Table.Th>{t('admin.required')}</Table.Th><Table.Th>{t('admin.active')}</Table.Th>
        </Table.Tr></Table.Thead>
        <Table.Tbody>
          {defs.data?.map((d) => (
            <Table.Tr key={d.id} style={{ cursor: 'pointer' }} onClick={() => setEditing(d)}>
              <Table.Td fw={500}>{label(d.labels, d.name)}<Text size="xs" c="dimmed">{d.name}</Text></Table.Td>
              <Table.Td><StatusChip tone="neutral" size="sm">{t(`fieldTypes.${d.type}`)}</StatusChip></Table.Td>
              <Table.Td>{d.required ? t('common.yes') : t('common.no')}</Table.Td>
              <Table.Td onClick={(e) => e.stopPropagation()}>
                <Switch checked={d.is_active} aria-label={t('admin.active')} onChange={() => toggle.mutate(d)} />
              </Table.Td>
            </Table.Tr>
          ))}
          {defs.data?.length === 0 && <Table.Tr><Table.Td colSpan={4}><Text c="dimmed" ta="center" py="md">{t('admin.noFields')}</Text></Table.Td></Table.Tr>}
        </Table.Tbody>
      </Table>
      {editing && <FieldModal entity={entity} def={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />}
    </Stack>
  )
}

function FieldModal({ entity, def, onClose }: { entity: string; def: Def | null; onClose: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [it, setIt] = useState(def?.labels.it ?? '')
  const [en, setEn] = useState(def?.labels.en ?? '')
  const [type, setType] = useState<FieldType>(def?.type ?? 'text')
  const [required, setRequired] = useState(def?.required ?? false)
  const [options, setOptions] = useState<FieldOption[]>(def?.options ?? [])
  const withOptions = type === 'select' || type === 'multi_select'

  const save = useMutation({
    mutationFn: () => {
      const body = { labels: { it, en }, required, options: withOptions ? options : [] }
      return def
        ? api(`/custom-fields/${def.id}/`, { method: 'PATCH', body })
        : api('/custom-fields/', { method: 'POST', body: { ...body, entity_type: entity, type } })
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['custom-fields'] })
      void qc.invalidateQueries({ queryKey: ['meta'] })
      notifications.show({ color: 'green', message: t('admin.saved') })
      onClose()
    },
  })
  const setOpt = (i: number, patch: Partial<FieldOption> & { labels?: Labels }) =>
    setOptions((o) => o.map((x, j) => (j === i ? { ...x, ...patch } : x)))

  return (
    <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened onClose={onClose} title={def ? t('admin.editField') : t('admin.newField')} size="xl">
      <form onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
        <Stack gap="sm">
          <Group grow>
            <TextInput label={`${t('admin.fieldLabel')} (IT)`} required value={it} onChange={(e) => setIt(e.currentTarget.value)} />
            <TextInput label={`${t('admin.fieldLabel')} (EN)`} value={en} onChange={(e) => setEn(e.currentTarget.value)} />
          </Group>
          <Select label={t('admin.fieldType')} allowDeselect={false} disabled={!!def} value={type}
            data={TYPES.map((x) => ({ value: x, label: t(`fieldTypes.${x}`) }))} onChange={(v) => v && setType(v as FieldType)} />
          <Checkbox label={t('admin.required')} checked={required} onChange={(e) => setRequired(e.currentTarget.checked)} />
          {withOptions && (
            <Stack gap={6}>
              <Text size="sm" fw={500}>{t('admin.options')}</Text>
              {options.map((o, i) => (
                <Group key={i} gap="xs" wrap="nowrap" align="flex-end">
                  <TextInput placeholder="value" aria-label="value" w={130} value={o.value} disabled={!!def && !!def.options.find((x) => x.value === o.value)}
                    onChange={(e) => setOpt(i, { value: e.currentTarget.value.toLowerCase().replace(/[^a-z0-9_-]/g, '-') })} />
                  <TextInput placeholder="IT" aria-label="it" value={o.labels.it ?? ''} onChange={(e) => setOpt(i, { labels: { ...o.labels, it: e.currentTarget.value } })} />
                  <TextInput placeholder="EN" aria-label="en" value={o.labels.en ?? ''} onChange={(e) => setOpt(i, { labels: { ...o.labels, en: e.currentTarget.value } })} />
                  <Select aria-label={t('admin.tone')} w={150} allowDeselect placeholder={t('admin.tone')} value={o.tone ?? null}
                    leftSection={o.tone ? <ToneDot tone={o.tone as Tone} /> : undefined}
                    data={TONES.map((x) => ({ value: x, label: t(`tone.${x}`) }))}
                    onChange={(v) => setOpt(i, { tone: (v ?? undefined) as FieldOption['tone'] })} />
                  <ActionIcon color="red" variant="subtle" aria-label="remove" onClick={() => setOptions((x) => x.filter((_, j) => j !== i))}><IconTrash size={16} /></ActionIcon>
                </Group>
              ))}
              <Group><Button size="xs" variant="default" onClick={() => setOptions((o) => [...o, { value: '', labels: {} }])}>{t('admin.addOption')}</Button></Group>
            </Stack>
          )}
          {save.isError && <Alert color="red" role="alert">{errorMessage(t, save.error)}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>{t('common.cancel')}</Button>
            <Button type="submit" loading={save.isPending}>{t('common.save')}</Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  )
}
