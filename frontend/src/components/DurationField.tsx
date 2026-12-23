import { Group, Input, NumberInput, TextInput } from '@mantine/core'
import { useId } from 'react'
import { useTranslation } from 'react-i18next'
import { formatDuration, joinDuration, splitDuration } from '../duration'

/** Durata inserita come giorni / ore / minuti; il valore è in minuti (null = vuoto). */
export function DurationField({ label, description, required, disabled, value, onChange }: {
  label: string
  description?: string
  required?: boolean
  disabled?: boolean
  value: number | null | undefined
  onChange: (minutes: number | null) => void
}) {
  const { t } = useTranslation()
  const id = useId()
  if (disabled) return <TextInput label={label} description={description} readOnly disabled value={value === null || value === undefined ? '—' : formatDuration(value, t)} />
  const { d, h, m } = splitDuration(value)
  const empty = value === null || value === undefined
  const set = (nd: number | string, nh: number | string, nm: number | string) => onChange(nd === '' && nh === '' && nm === '' ? null : joinDuration(Number(nd) || 0, Number(nh) || 0, Number(nm) || 0))
  return (
    <Input.Wrapper label={label} description={description} required={required} id={id}>
      <Group gap="xs" wrap="nowrap" mt={4}>
        <NumberInput aria-label={`${label} — ${t('duration.days')}`} suffix={` ${t('duration.dShort')}`} min={0} w={90} value={empty ? '' : d} onChange={(v) => set(v, empty ? '' : h, empty ? '' : m)} />
        <NumberInput aria-label={`${label} — ${t('duration.hours')}`} suffix={` ${t('duration.hShort')}`} min={0} max={23} w={90} value={empty ? '' : h} onChange={(v) => set(empty ? '' : d, v, empty ? '' : m)} />
        <NumberInput aria-label={`${label} — ${t('duration.minutes')}`} suffix={` ${t('duration.mShort')}`} min={0} max={59} w={100} value={empty ? '' : m} onChange={(v) => set(empty ? '' : d, empty ? '' : h, v)} />
      </Group>
    </Input.Wrapper>
  )
}
