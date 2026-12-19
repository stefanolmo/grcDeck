import { ActionIcon, Button, Group, MultiSelect, NumberInput, Paper, SegmentedControl, Select, Stack, Text, TextInput } from '@mantine/core'
import { IconPlus, IconTrash } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import { useLabel } from '../../meta'
import type { Cond, Question } from './engine'

const OPS = ['eq', 'in', 'contains', 'gt', 'lt'] as const
type Leaf = Extract<Cond, { q: string }>
const emptyLeaf = (q: Question | undefined): Leaf => ({ q: q?.code ?? '', op: 'eq', value: '' })

/** Costruttore di condizioni «mostra se» a menu: gruppi AND/OR annidabili; cita solo domande che precedono. */
export function ConditionEditor({ value, onChange, available, title }: {
  value: Cond | null | undefined; onChange: (c: Cond | null) => void; available: Question[]; title: string
}) {
  const { t } = useTranslation()
  if (!value) {
    return (
      <Group gap="xs">
        <Text size="sm" c="dimmed">{title}: {t('questionnaires.cond.always')}</Text>
        <Button size="compact-xs" variant="subtle" disabled={available.length === 0} onClick={() => onChange({ all: [emptyLeaf(available[0])] })}>
          {t('questionnaires.cond.add')}
        </Button>
        {available.length === 0 && <Text size="xs" c="dimmed">{t('questionnaires.cond.noPrevious')}</Text>}
      </Group>
    )
  }
  return (
    <Stack gap={4}>
      <Group gap="xs"><Text size="sm" fw={600}>{title}</Text><Button size="compact-xs" variant="subtle" onClick={() => onChange(null)}>{t('questionnaires.cond.remove')}</Button></Group>
      <CondGroup node={value} available={available} onChange={(c) => onChange(c)} onRemove={null} />
    </Stack>
  )
}

function CondGroup({ node, available, onChange, onRemove }: { node: Cond; available: Question[]; onChange: (c: Cond) => void; onRemove: (() => void) | null }) {
  const { t } = useTranslation()
  if ('all' in node || 'any' in node) {
    const key = 'all' in node ? 'all' : 'any'
    const items = ('all' in node ? node.all : node.any) as Cond[]
    const set = (next: Cond[]) => onChange(key === 'all' ? { all: next } : { any: next })
    return (
      <Paper withBorder p="xs" radius="md">
        <Stack gap="xs">
          <Row>
            <SegmentedControl size="xs" aria-label={t('questionnaires.cond.combine')} value={key}
              data={[{ value: 'all', label: t('questionnaires.cond.all') }, { value: 'any', label: t('questionnaires.cond.any') }]}
              onChange={(v) => onChange(v === 'all' ? { all: items } : { any: items })} />
            {onRemove && <ActionIcon variant="subtle" color="red" aria-label={t('questionnaires.cond.removeGroup')} onClick={onRemove}><IconTrash size={16} /></ActionIcon>}
          </Row>
          {items.map((c, i) => (
            <CondGroup key={i} node={c} available={available} onChange={(n) => set(items.map((x, j) => (j === i ? n : x)))}
              onRemove={items.length > 1 || onRemove ? () => { const rest = items.filter((_, j) => j !== i); if (rest.length) set(rest); else onRemove?.() } : null} />
          ))}
          <Row>
            <Button size="compact-xs" variant="light" leftSection={<IconPlus size={12} />} onClick={() => set([...items, emptyLeaf(available[0])])}>{t('questionnaires.cond.addRow')}</Button>
            <Button size="compact-xs" variant="subtle" onClick={() => set([...items, { any: [emptyLeaf(available[0])] }])}>{t('questionnaires.cond.addGroup')}</Button>
          </Row>
        </Stack>
      </Paper>
    )
  }
  return <LeafEditor leaf={node} available={available} onChange={onChange} onRemove={onRemove} />
}

function Row({ children }: { children: React.ReactNode }) {
  return <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>{children}</div>
}

function LeafEditor({ leaf, available, onChange, onRemove }: { leaf: Leaf; available: Question[]; onChange: (c: Cond) => void; onRemove: (() => void) | null }) {
  const { t } = useTranslation()
  const label = useLabel()
  const ref = available.find((q) => q.code === leaf.q)
  const options = (ref?.options ?? []).map((o) => ({ value: o.code, label: label(o.label, o.code) }))
  const isChoice = ref?.type === 'single_choice' || ref?.type === 'multi_choice'
  const numeric = ref?.type === 'number' || ref?.type === 'scale'
  const ops = OPS.filter((o) => (o === 'gt' || o === 'lt' ? numeric : o === 'contains' ? ref?.type !== 'yes_no' && !numeric : true))
  const valueInput = (() => {
    if (leaf.op === 'in') {
      return isChoice
        ? <MultiSelect aria-label={t('questionnaires.cond.value')} data={options} value={(leaf.value as string[]) ?? []} onChange={(v) => onChange({ ...leaf, value: v })} miw={180} />
        : <TextInput aria-label={t('questionnaires.cond.valueList')} placeholder={t('questionnaires.cond.valueList')} value={Array.isArray(leaf.value) ? (leaf.value as string[]).join(', ') : ''}
            onChange={(e) => onChange({ ...leaf, value: e.currentTarget.value.split(',').map((x) => x.trim()).filter(Boolean) })} />
    }
    if (ref?.type === 'yes_no') return <Select aria-label={t('questionnaires.cond.value')} allowDeselect={false} data={[{ value: 'true', label: t('common.yes') }, { value: 'false', label: t('common.no') }]} value={String(leaf.value)} onChange={(v) => onChange({ ...leaf, value: v === 'true' })} w={110} />
    if (isChoice) return <Select aria-label={t('questionnaires.cond.value')} data={options} value={leaf.value ? String(leaf.value) : null} onChange={(v) => onChange({ ...leaf, value: v })} miw={180} />
    if (numeric) return <NumberInput aria-label={t('questionnaires.cond.value')} value={typeof leaf.value === 'number' ? leaf.value : ''} onChange={(v) => onChange({ ...leaf, value: v === '' ? 0 : v })} w={110} />
    return <TextInput aria-label={t('questionnaires.cond.value')} value={String(leaf.value ?? '')} onChange={(e) => onChange({ ...leaf, value: e.currentTarget.value })} />
  })()
  return (
    <Row>
      <Select aria-label={t('questionnaires.cond.question')} allowDeselect={false} searchable data={available.map((q) => ({ value: q.code, label: `${q.code} · ${label(q.text, '')}`.slice(0, 70) }))}
        value={leaf.q || null} onChange={(v) => v && onChange({ q: v, op: 'eq', value: '' })} miw={220} error={leaf.q && !ref ? t('questionnaires.cond.unknown') : undefined} />
      <Select aria-label={t('questionnaires.cond.operator')} allowDeselect={false} data={ops.map((o) => ({ value: o, label: t(`questionnaires.cond.ops.${o}`) }))} value={leaf.op}
        onChange={(v) => v && onChange({ ...leaf, op: v as Leaf['op'], value: v === 'in' ? [] : leaf.op === 'in' ? '' : leaf.value })} w={150} />
      {valueInput}
      {onRemove && <ActionIcon variant="subtle" color="red" aria-label={t('questionnaires.cond.removeRow')} onClick={onRemove}><IconTrash size={16} /></ActionIcon>}
    </Row>
  )
}
