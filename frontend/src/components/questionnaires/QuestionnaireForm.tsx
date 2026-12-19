import { Anchor, Button, Checkbox, FileInput, Group, NumberInput, Radio, SegmentedControl, Stack, Text, TextInput, Textarea, Title } from '@mantine/core'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { uploadFile } from '../../api'
import { errorMessage } from '../../errors'
import { useLabel } from '../../meta'
import { DateField } from '../DateField'
import { Notice } from '../ui/Notice'
import { visibility, type Answers, type Question, type Structure } from './engine'

interface Props {
  structure: Structure
  answers: Answers
  onChange: (code: string, value: unknown) => void
  readOnly?: boolean
  errors?: Record<string, string> // codice domanda → messaggio già tradotto
  comments?: Record<string, string> // commenti del revisore per domanda
  onComment?: (code: string, text: string) => void // presente = modalità revisione (si possono scrivere commenti)
  files?: FileApi // portale: carica e scarica con le credenziali del portale (predefinito: API interne)
}

export interface FileApi { upload: (f: File) => Promise<{ id: string; name: string }>; href: (id: string) => string }
const internalFiles: FileApi = { upload: (f) => uploadFile(f), href: (id) => `/api/files/${id}/download` }

/** Unico componente di compilazione: dentro GRaCe (risposte) e, dal 3.7, nel portale fornitori. Mostra solo ciò che le condizioni lasciano visibile. */
export function QuestionnaireForm({ structure, answers, onChange, readOnly, errors = {}, comments = {}, onComment, files = internalFiles }: Props) {
  const label = useLabel()
  const { t } = useTranslation()
  const { vs, vq } = useMemo(() => visibility(structure, answers), [structure, answers])
  const sections = (structure.sections ?? []).filter((s) => vs.has(s.code))
  if (sections.length === 0) return <Text c="dimmed" size="sm">{t('questionnaires.formEmpty')}</Text>
  return (
    <Stack gap="xl">
      {sections.map((s) => (
        <Stack key={s.code} gap="md" component="section" aria-labelledby={`sec-${s.code}`}>
          <div>
            <Title order={4} id={`sec-${s.code}`}>{label(s.title, s.code)}</Title>
            {s.description && <Text size="sm" c="dimmed">{label(s.description)}</Text>}
          </div>
          {s.questions.filter((q) => vq.has(q.code)).map((q) => (
            <QuestionField key={q.code} q={q} value={answers[q.code]} onChange={(v) => onChange(q.code, v)} readOnly={readOnly}
              error={errors[q.code]} comment={comments[q.code]} onComment={onComment ? (x) => onComment(q.code, x) : undefined} files={files} />
          ))}
        </Stack>
      ))}
    </Stack>
  )
}

function QuestionField({ q, value, onChange, readOnly, error, comment, onComment, files }: {
  q: Question; value: unknown; onChange: (v: unknown) => void; readOnly?: boolean; error?: string
  comment?: string; onComment?: (text: string) => void; files: FileApi
}) {
  const label = useLabel()
  const { t } = useTranslation()
  const common = { label: label(q.text, q.code), description: q.help ? label(q.help) : undefined, required: !!q.required, error, disabled: readOnly }
  const opts = (q.options ?? []).map((o) => ({ value: o.code, label: label(o.label, o.code) }))
  const clearable = !readOnly && value !== undefined && value !== null && value !== ''
  let input: React.ReactNode
  switch (q.type) {
    case 'short_text':
      input = <TextInput {...common} maxLength={500} value={(value as string) ?? ''} onChange={(e) => onChange(e.currentTarget.value || null)} />
      break
    case 'long_text':
      input = <Textarea {...common} autosize minRows={3} maxLength={20000} value={(value as string) ?? ''} onChange={(e) => onChange(e.currentTarget.value || null)} />
      break
    case 'yes_no':
      input = (
        <Radio.Group {...common} value={value === true ? 'yes' : value === false ? 'no' : ''} onChange={(v) => onChange(v === 'yes')}>
          <Group mt={4}><Radio value="yes" label={t('common.yes')} disabled={readOnly} /><Radio value="no" label={t('common.no')} disabled={readOnly} /></Group>
        </Radio.Group>
      )
      break
    case 'single_choice':
      input = (
        <Radio.Group {...common} value={(value as string) ?? ''} onChange={(v) => onChange(v)}>
          <Stack gap={6} mt={4}>{opts.map((o) => <Radio key={o.value} value={o.value} label={o.label} disabled={readOnly} />)}</Stack>
        </Radio.Group>
      )
      break
    case 'multi_choice':
      input = (
        <Checkbox.Group {...common} value={(value as string[]) ?? []} onChange={(v) => onChange(v.length ? v : null)}>
          <Stack gap={6} mt={4}>{opts.map((o) => <Checkbox key={o.value} value={o.value} label={o.label} disabled={readOnly} />)}</Stack>
        </Checkbox.Group>
      )
      break
    case 'number':
      input = <NumberInput {...common} min={q.min ?? undefined} max={q.max ?? undefined} value={(value as number | null) ?? ''} onChange={(v) => onChange(v === '' ? null : v)} maw={240} />
      break
    case 'date':
      input = <DateField label={common.label} description={common.description} required={common.required} disabled={readOnly} value={(value as string) ?? null} onChange={onChange} />
      break
    case 'scale': {
      const sc = q.scale ?? { min: 1, max: 5 }
      const data = Array.from({ length: sc.max - sc.min + 1 }, (_, i) => String(sc.min + i))
      input = (
        <Stack gap={4}>
          <Text size="sm" fw={500} id={`lbl-${q.code}`}>{common.label}{q.required && <span aria-hidden> *</span>}</Text>
          {common.description && <Text size="xs" c="dimmed">{common.description}</Text>}
          <SegmentedControl aria-labelledby={`lbl-${q.code}`} data={data} disabled={readOnly} value={value == null ? '' : String(value)} onChange={(v) => onChange(Number(v))} w="fit-content" />
          {(sc.min_label || sc.max_label) && (
            <Group justify="space-between" maw={420}>
              <Text size="xs" c="dimmed">{sc.min} = {label(sc.min_label)}</Text><Text size="xs" c="dimmed">{sc.max} = {label(sc.max_label)}</Text>
            </Group>
          )}
          {error && <Text size="xs" c="red" role="alert">{error}</Text>}
        </Stack>
      )
      break
    }
    case 'attachment':
      input = <Attachments {...common} files={files} ids={(value as string[]) ?? []} max={q.max_files ?? 5} onChange={(v) => onChange(v.length ? v : null)} />
      break
    default:
      input = null
  }
  return (
    <Stack gap={6}>
      {input}
      {clearable && ['yes_no', 'single_choice', 'scale'].includes(q.type) && (
        <Group><Button size="compact-xs" variant="subtle" onClick={() => onChange(null)}>{t('questionnaires.clearAnswer')}</Button></Group>
      )}
      {onComment ? (
        <Textarea label={t('questionnaires.reviewerComment')} autosize minRows={1} value={comment ?? ''} onChange={(e) => onComment(e.currentTarget.value)} />
      ) : comment ? (
        <Notice tone="warn" role="status"><Text size="sm" fw={600}>{t('questionnaires.reviewerComment')}</Text><Text size="sm">{comment}</Text></Notice>
      ) : null}
    </Stack>
  )
}

function Attachments({ ids, max, onChange, label, description, required, error, disabled, files }: {
  files: FileApi; ids: string[]; max: number; onChange: (v: string[]) => void; label: string; description?: string; required?: boolean; error?: string; disabled?: boolean
}) {
  const { t } = useTranslation()
  const [names, setNames] = useState<Record<string, string>>({})
  const [err, setErr] = useState<string | null>(null)
  return (
    <Stack gap={4}>
      <FileInput label={label} description={description} required={required} error={error ?? err ?? undefined} disabled={disabled || ids.length >= max}
        placeholder={t('entity.addFile')} value={null} clearable={false}
        onChange={async (f) => {
          if (!f) return
          try { const info = await files.upload(f); setNames((n) => ({ ...n, [info.id]: info.name })); onChange([...ids, info.id]); setErr(null) } catch (e) { setErr(errorMessage(t, e)) }
        }} />
      {ids.map((id, i) => (
        <Group key={id} gap="xs">
          <Anchor underline="always" size="sm" href={files.href(id)}>{names[id] ?? t('questionnaires.attachmentN', { n: i + 1 })}</Anchor>
          {!disabled && <Button size="compact-xs" variant="subtle" onClick={() => onChange(ids.filter((x) => x !== id))}>{t('entity.remove')}</Button>}
        </Group>
      ))}
    </Stack>
  )
}
