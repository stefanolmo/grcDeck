import { Checkbox, FileInput, Group, MultiSelect, NumberInput, Select, Text, TextInput, Textarea, Anchor } from '@mantine/core'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { uploadFile, type FieldDef, type FileInfo } from '../../api'
import { useLabel } from '../../meta'
import { DateField } from '../DateField'
import { ToneDot, type Tone } from '../ui/StatusChip'

interface Props {
  def: FieldDef
  value: unknown
  onChange: (v: unknown) => void
  disabled?: boolean
  onError?: (e: unknown) => void
}

/** Input generato dal tipo di custom field. Il valore è già nel formato atteso dall'API. */
export function FieldInput({ def, value, onChange, disabled, onError }: Props) {
  const label = useLabel()
  const { t } = useTranslation()
  const [uploading, setUploading] = useState(false)
  const common = {
    label: label(def.labels, def.name),
    description: label(def.help_text) || undefined,
    required: def.required,
    disabled,
  }
  switch (def.type) {
    case 'text':
      return <TextInput {...common} value={(value as string) ?? ''} onChange={(e) => onChange(e.currentTarget.value || null)} />
    case 'long_text':
      return <Textarea {...common} autosize minRows={2} value={(value as string) ?? ''} onChange={(e) => onChange(e.currentTarget.value || null)} />
    case 'number':
      return <NumberInput {...common} value={(value as number | null) ?? ''} onChange={(v) => onChange(v === '' ? null : v)} />
    case 'date':
      return <DateField label={common.label} description={common.description} required={def.required} disabled={disabled}
        value={(value as string | null) ?? null} onChange={onChange} />
    case 'link':
      return <TextInput {...common} type="url" placeholder="https://" value={(value as string) ?? ''} onChange={(e) => onChange(e.currentTarget.value || null)} />
    case 'checkbox':
      return <Checkbox {...common} checked={value === true} onChange={(e) => onChange(e.currentTarget.checked)} />
    case 'select': {
      const tones = new Map(def.options.map((o) => [o.value, o.tone as Tone | undefined]))
      const current = tones.get(value as string)
      return (
        <Select {...common} clearable={!def.required} value={(value as string) ?? null}
          leftSection={current ? <ToneDot tone={current} /> : undefined}
          data={def.options.map((o) => ({ value: o.value, label: label(o.labels, o.value) }))}
          renderOption={({ option }) => {
            const tone = tones.get(option.value)
            return <Group gap={8} wrap="nowrap">{tone && <ToneDot tone={tone} />}<span>{option.label}</span></Group>
          }}
          onChange={(v) => onChange(v)} />
      )
    }
    case 'multi_select':
      return (
        <MultiSelect {...common} clearable value={(value as string[]) ?? []}
          data={def.options.map((o) => ({ value: o.value, label: label(o.labels, o.value) }))}
          onChange={(v) => onChange(v.length ? v : null)} />
      )
    case 'file': {
      const files = (value as FileInfo[] | null) ?? []
      return (
        <div>
          <FileInput {...common} placeholder={t('entity.addFile')} clearable={false} value={null}
            disabled={disabled || uploading}
            onChange={async (f) => {
              if (!f) return
              setUploading(true)
              try {
                onChange([...files, await uploadFile(f)])
              } catch (e) {
                onError?.(e)
              } finally {
                setUploading(false)
              }
            }} />
          {files.map((f) => (
            <Group key={f.id} gap="xs" mt={4}>
              <Anchor href={`/api/files/${f.id}/download`} size="sm">{f.name}</Anchor>
              <Text size="xs" c="dimmed">{Math.max(1, Math.round(f.size / 1024))} KB</Text>
              {!disabled && (
                <Anchor size="xs" c="red" component="button" type="button"
                  onClick={() => onChange(files.filter((x) => x.id !== f.id).length ? files.filter((x) => x.id !== f.id) : null)}>
                  {t('entity.remove')}
                </Anchor>
              )}
            </Group>
          ))}
        </div>
      )
    }
  }
}

/** Converte il valore ricevuto dall'API nel formato da rimandare in scrittura. */
export function toWriteValue(def: FieldDef, v: unknown): unknown {
  if (def.type === 'file') return ((v as FileInfo[] | null) ?? []).map((f) => f.id)
  return v ?? null
}
