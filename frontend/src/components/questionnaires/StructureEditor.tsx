import { Accordion, ActionIcon, Alert, Button, Grid, Group, NumberInput, Paper, Select, Stack, Switch, Tabs, Text, TextInput, Textarea, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconArrowDown, IconArrowUp, IconCopy, IconPlus, IconTrash } from '@tabler/icons-react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, ApiError, type Entity } from '../../api'
import { errorMessage } from '../../errors'
import { Notice } from '../ui/Notice'
import { ConditionEditor } from './ConditionEditor'
import { evaluate, questionList, type Answers, type Band, type Labels, type Option, type Question, type QType, type Section, type Structure } from './engine'
import { QuestionnaireForm } from './QuestionnaireForm'

const TYPES: QType[] = ['short_text', 'long_text', 'yes_no', 'single_choice', 'multi_choice', 'number', 'date', 'scale', 'attachment']
const move = <T,>(a: T[], i: number, d: number) => { const j = i + d; if (j < 0 || j >= a.length) return a; const c = [...a]; [c[i], c[j]] = [c[j], c[i]]; return c }
const nextCode = (prefix: string, used: Set<string>) => { let n = 1; while (used.has(`${prefix}${n}`)) n++; return `${prefix}${n}` }
const usedCodes = (s: Structure) => new Set([...(s.sections ?? []).map((x) => x.code), ...questionList(s).map((q) => q.code)])

/** Rinomina un codice domanda anche nelle condizioni che lo citano. */
function renameRefs(s: Structure, from: string, to: string): Structure {
  const fix = (c: unknown): unknown => {
    if (!c || typeof c !== 'object') return c
    const o = c as Record<string, unknown>
    if ('all' in o) return { all: (o.all as unknown[]).map(fix) }
    if ('any' in o) return { any: (o.any as unknown[]).map(fix) }
    return o.q === from ? { ...o, q: to } : o
  }
  return {
    ...s,
    sections: s.sections.map((sec) => ({ ...sec, show_if: fix(sec.show_if) as Section['show_if'], questions: sec.questions.map((q) => ({ ...q, show_if: fix(q.show_if) as Question['show_if'] })) })),
    outcome: s.outcome ? { ...s.outcome, rules: (s.outcome.rules ?? []).map((r) => ({ ...r, when: fix(r.when) as typeof r.when })) } : s.outcome,
  }
}

function LabelFields({ label, value, onChange, multiline, required }: { required?: boolean; label: string; value: Labels | undefined; onChange: (v: Labels) => void; multiline?: boolean }) {
  const { t } = useTranslation()
  const C = multiline ? Textarea : TextInput
  return (
    <Group grow align="flex-start">
      <C label={`${label} (IT)`} required={required} value={value?.it ?? ''} onChange={(e) => onChange({ ...value, it: e.currentTarget.value })} {...(multiline ? { autosize: true, minRows: 1 } : {})} />
      <C label={`${label} (EN)`} description={t('questionnaires.enFallback')} value={value?.en ?? ''} onChange={(e) => onChange({ ...value, en: e.currentTarget.value })} {...(multiline ? { autosize: true, minRows: 1 } : {})} />
    </Group>
  )
}

export function StructureEditor({ version, readOnly }: { version: Entity; readOnly: boolean }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const initial = (version.fields.structure as Structure) ?? { sections: [] }
  const [s, setS] = useState<Structure>({ ...initial, sections: initial.sections ?? [] })
  const [dirty, setDirty] = useState(false)
  const [errors, setErrors] = useState<{ path: string; code: string }[]>([])
  const [error, setError] = useState<string | null>(null)
  const [answers, setAnswers] = useState<Answers>({})
  const [ver, setVer] = useState(version.version)
  const edit = (fn: (x: Structure) => Structure) => { setS((cur) => fn(cur)); setDirty(true) }
  const save = useMutation({
    mutationFn: () => api<Entity>(`/questionnaires/versions/${version.id}/`, { method: 'PATCH', body: { fields: { structure: s }, version: ver } }),
    onSuccess: (r) => { setVer(r.version); setDirty(false); setErrors([]); setError(null); notifications.show({ color: 'green', message: t('entity.saved') }); void qc.invalidateQueries({ queryKey: ['qversions'] }) },
    onError: (e) => {
      if (e instanceof ApiError && e.code === 'structure_invalid') setErrors((e.data as { errors: { path: string; code: string }[] }).errors ?? [])
      setError(errorMessage(t, e))
    },
  })
  const evaluation = useMemo(() => evaluate(s, answers), [s, answers])
  const all = questionList(s)
  const setSection = (i: number, patch: Partial<Section>) => edit((x) => ({ ...x, sections: x.sections.map((sec, j) => (j === i ? { ...sec, ...patch } : sec)) }))
  const setQuestion = (si: number, qi: number, patch: Partial<Question>) =>
    edit((x) => ({ ...x, sections: x.sections.map((sec, j) => (j === si ? { ...sec, questions: sec.questions.map((q, k) => (k === qi ? { ...q, ...patch } : q)) } : sec)) }))
  const before = (si: number, qi?: number) => {
    const out: Question[] = []
    for (let a = 0; a <= si; a++) for (let b = 0; b < s.sections[a].questions.length; b++) { if (a === si && (qi === undefined || b >= qi)) break; out.push(s.sections[a].questions[b]) }
    return out
  }
  const ro = readOnly
  return (
    <Grid gap="lg">
      <Grid.Col span={{ base: 12, lg: 7 }}>
        <Stack gap="md">
          {!ro && (
            <Group justify="space-between" style={{ position: 'sticky', top: 0, zIndex: 5, background: 'var(--mantine-color-body)', paddingBlock: 8 }}>
              <Text size="sm" c={dirty ? undefined : 'dimmed'} role="status">{dirty ? t('questionnaires.editor.unsaved') : t('questionnaires.editor.saved')}</Text>
              <Button loading={save.isPending} disabled={!dirty} onClick={() => save.mutate()}>{t('common.save')}</Button>
            </Group>
          )}
          {error && (
            <Alert color="red" role="alert">
              {error}
              {errors.length > 0 && <ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>{errors.slice(0, 8).map((e, i) => <li key={i}><code>{e.path || '—'}</code>: {t(`questionnaires.structureErrors.${e.code}`, { defaultValue: e.code })}</li>)}</ul>}
            </Alert>
          )}
          <Tabs defaultValue="sections" keepMounted={false}>
            <Tabs.List mb="md">
              <Tabs.Tab value="sections">{t('questionnaires.editor.sections')}</Tabs.Tab>
              <Tabs.Tab value="outcome">{t('questionnaires.editor.outcome')}</Tabs.Tab>
            </Tabs.List>
            <Tabs.Panel value="sections">
              <Stack gap="md">
                <Select label={t('questionnaires.editor.scoring')} description={t('questionnaires.editor.scoringHelp')} disabled={ro} allowDeselect={false} w={320}
                  data={[{ value: 'sum', label: t('questionnaires.editor.scoringSum') }, { value: 'weighted', label: t('questionnaires.editor.scoringWeighted') }]}
                  value={s.scoring?.mode ?? 'sum'} onChange={(v) => edit((x) => ({ ...x, scoring: { mode: (v as 'sum' | 'weighted') ?? 'sum' } }))} />
                {s.sections.map((sec, si) => (
                  <Paper key={si} withBorder p="md" radius="md">
                    <Stack gap="sm">
                      <Group justify="space-between" align="flex-end">
                        <Title order={5}>{t('questionnaires.editor.section')} {si + 1}</Title>
                        {!ro && (
                          <Group gap={4}>
                            <ActionIcon variant="subtle" aria-label={t('questionnaires.editor.up')} disabled={si === 0} onClick={() => edit((x) => ({ ...x, sections: move(x.sections, si, -1) }))}><IconArrowUp size={16} /></ActionIcon>
                            <ActionIcon variant="subtle" aria-label={t('questionnaires.editor.down')} disabled={si === s.sections.length - 1} onClick={() => edit((x) => ({ ...x, sections: move(x.sections, si, 1) }))}><IconArrowDown size={16} /></ActionIcon>
                            <ActionIcon variant="subtle" color="red" aria-label={t('questionnaires.editor.remove')} onClick={() => edit((x) => ({ ...x, sections: x.sections.filter((_, j) => j !== si) }))}><IconTrash size={16} /></ActionIcon>
                          </Group>
                        )}
                      </Group>
                      <TextInput label={t('questionnaires.editor.code')} required disabled={ro} value={sec.code} maw={220} onChange={(e) => setSection(si, { code: e.currentTarget.value })} />
                      <LabelFields required label={t('questionnaires.editor.title')} value={sec.title} onChange={(v) => setSection(si, { title: v })} />
                      {!ro || sec.show_if ? <ConditionEditor title={t('questionnaires.cond.sectionShowIf')} value={sec.show_if} available={before(si)} onChange={(c) => setSection(si, { show_if: c })} /> : null}
                      <Accordion variant="separated" multiple>
                        {sec.questions.map((q, qi) => (
                          <Accordion.Item key={qi} value={`${si}-${qi}`}>
                            <Accordion.Control>{q.code} · {(q.text?.it || t('questionnaires.editor.noText')).slice(0, 80)}</Accordion.Control>
                            <Accordion.Panel>
                              <QuestionEditor q={q} ro={ro} available={before(si, qi)}
                                onChange={(patch) => {
                                  if (patch.code && patch.code !== q.code) { const to = patch.code; edit((x) => renameRefs({ ...x, sections: x.sections.map((a, j) => (j === si ? { ...a, questions: a.questions.map((b, k) => (k === qi ? { ...b, ...patch } : b)) } : a)) }, q.code, to)) } else setQuestion(si, qi, patch)
                                }}
                                onUp={() => edit((x) => ({ ...x, sections: x.sections.map((a, j) => (j === si ? { ...a, questions: move(a.questions, qi, -1) } : a)) }))}
                                onDown={() => edit((x) => ({ ...x, sections: x.sections.map((a, j) => (j === si ? { ...a, questions: move(a.questions, qi, 1) } : a)) }))}
                                onDuplicate={() => edit((x) => { const code = nextCode('q', usedCodes(x)); return { ...x, sections: x.sections.map((a, j) => (j === si ? { ...a, questions: [...a.questions.slice(0, qi + 1), { ...structuredClone(q), code, show_if: undefined }, ...a.questions.slice(qi + 1)] } : a)) } })}
                                onRemove={() => edit((x) => ({ ...x, sections: x.sections.map((a, j) => (j === si ? { ...a, questions: a.questions.filter((_, k) => k !== qi) } : a)) }))} />
                            </Accordion.Panel>
                          </Accordion.Item>
                        ))}
                      </Accordion>
                      {!ro && (
                        <Group>
                          <Button size="xs" variant="light" leftSection={<IconPlus size={14} />}
                            onClick={() => edit((x) => ({ ...x, sections: x.sections.map((a, j) => (j === si ? { ...a, questions: [...a.questions, { code: nextCode('q', usedCodes(x)), type: 'short_text', text: { it: '' } }] } : a)) }))}>
                            {t('questionnaires.editor.addQuestion')}
                          </Button>
                        </Group>
                      )}
                    </Stack>
                  </Paper>
                ))}
                {!ro && (
                  <Group>
                    <Button variant="light" leftSection={<IconPlus size={14} />} onClick={() => edit((x) => ({ ...x, sections: [...x.sections, { code: nextCode('s', usedCodes(x)), title: { it: '' }, questions: [] }] }))}>
                      {t('questionnaires.editor.addSection')}
                    </Button>
                  </Group>
                )}
              </Stack>
            </Tabs.Panel>
            <Tabs.Panel value="outcome"><OutcomeEditor s={s} ro={ro} edit={edit} all={all} /></Tabs.Panel>
          </Tabs>
        </Stack>
      </Grid.Col>
      <Grid.Col span={{ base: 12, lg: 5 }}>
        <Stack gap="md" style={{ position: 'sticky', top: 8 }}>
          <Title order={5}>{t('questionnaires.editor.preview')}</Title>
          <Text size="xs" c="dimmed">{t('questionnaires.editor.previewHelp')}</Text>
          <Paper withBorder p="md" radius="md" mah="70vh" style={{ overflow: 'auto' }} tabIndex={0} role="region" aria-label={t('questionnaires.editor.preview')}>
            <QuestionnaireForm structure={s} answers={answers} onChange={(c, v) => setAnswers((a) => ({ ...a, [c]: v }))} />
          </Paper>
          <Notice tone="info" role="status">
            <Text size="sm">{t('questionnaires.score')}: <b>{evaluation.score}</b> / {evaluation.max}</Text>
            <Text size="sm">{t('questionnaires.outcome')}: <b>{evaluation.outcome ? (evaluation.outcome.label.it || evaluation.outcome.code) : t('questionnaires.noOutcome')}</b>
              {evaluation.outcome && ` (${t(`questionnaires.source.${evaluation.outcome.source}`)})`}</Text>
          </Notice>
        </Stack>
      </Grid.Col>
    </Grid>
  )
}

function QuestionEditor({ q, ro, available, onChange, onUp, onDown, onDuplicate, onRemove }: {
  q: Question; ro: boolean; available: Question[]; onChange: (p: Partial<Question>) => void
  onUp: () => void; onDown: () => void; onDuplicate: () => void; onRemove: () => void
}) {
  const { t } = useTranslation()
  const typeData = TYPES.map((x) => ({ value: x, label: t(`questionnaires.types.${x}`) }))
  const options = q.options ?? []
  const setOpt = (i: number, patch: Partial<Option>) => onChange({ options: options.map((o, j) => (j === i ? { ...o, ...patch } : o)) })
  return (
    <Stack gap="sm">
      {!ro && (
        <Group gap={4} justify="flex-end">
          <ActionIcon variant="subtle" aria-label={t('questionnaires.editor.up')} onClick={onUp}><IconArrowUp size={16} /></ActionIcon>
          <ActionIcon variant="subtle" aria-label={t('questionnaires.editor.down')} onClick={onDown}><IconArrowDown size={16} /></ActionIcon>
          <ActionIcon variant="subtle" aria-label={t('questionnaires.editor.duplicate')} onClick={onDuplicate}><IconCopy size={16} /></ActionIcon>
          <ActionIcon variant="subtle" color="red" aria-label={t('questionnaires.editor.remove')} onClick={onRemove}><IconTrash size={16} /></ActionIcon>
        </Group>
      )}
      <Group grow align="flex-start">
        <TextInput label={t('questionnaires.editor.code')} required disabled={ro} value={q.code} onChange={(e) => onChange({ code: e.currentTarget.value })} />
        <Select label={t('questionnaires.editor.type')} disabled={ro} allowDeselect={false} data={typeData} value={q.type}
          onChange={(v) => v && onChange({ type: v as QType, ...(v === 'scale' && !q.scale ? { scale: { min: 1, max: 5 } } : {}) })} />
      </Group>
      <LabelFields required label={t('questionnaires.editor.text')} value={q.text} onChange={(v) => onChange({ text: v })} multiline />
      <LabelFields label={t('questionnaires.editor.help')} value={q.help} onChange={(v) => onChange({ help: v })} multiline />
      <Group align="flex-end">
        <Switch label={t('questionnaires.editor.required')} disabled={ro} checked={!!q.required} onChange={(e) => onChange({ required: e.currentTarget.checked })} />
        <NumberInput label={t('questionnaires.editor.weight')} description={t('questionnaires.editor.weightHelp')} min={0} disabled={ro} w={170} value={q.weight ?? ''} onChange={(v) => onChange({ weight: v === '' ? null : Number(v) })} />
      </Group>
      {(q.type === 'single_choice' || q.type === 'multi_choice') && (
        <Stack gap="xs">
          <Text size="sm" fw={600}>{t('questionnaires.editor.options')}</Text>
          {options.map((o, i) => (
            <Group key={i} align="flex-end" gap="xs" wrap="wrap">
              <TextInput label={t('questionnaires.editor.code')} size="xs" w={110} disabled={ro} value={o.code} onChange={(e) => setOpt(i, { code: e.currentTarget.value })} />
              <TextInput label={t('questionnaires.editor.optionLabel') + ' (IT)'} size="xs" disabled={ro} value={o.label?.it ?? ''} onChange={(e) => setOpt(i, { label: { ...o.label, it: e.currentTarget.value } })} />
              <TextInput label={t('questionnaires.editor.optionLabel') + ' (EN)'} size="xs" disabled={ro} value={o.label?.en ?? ''} onChange={(e) => setOpt(i, { label: { ...o.label, en: e.currentTarget.value } })} />
              <NumberInput label={t('questionnaires.editor.score')} size="xs" w={90} disabled={ro} value={o.score ?? ''} onChange={(v) => setOpt(i, { score: v === '' ? null : Number(v) })} />
              {!ro && <ActionIcon variant="subtle" color="red" aria-label={t('questionnaires.editor.remove')} onClick={() => onChange({ options: options.filter((_, j) => j !== i) })}><IconTrash size={14} /></ActionIcon>}
            </Group>
          ))}
          {!ro && <Group><Button size="compact-xs" variant="light" onClick={() => onChange({ options: [...options, { code: nextCode('o', new Set(options.map((o) => o.code))), label: { it: '' }, score: null }] })}>{t('questionnaires.editor.addOption')}</Button></Group>}
        </Stack>
      )}
      {q.type === 'yes_no' && (
        <Group>
          <NumberInput label={t('questionnaires.editor.yesScore')} w={140} disabled={ro} value={q.yes_score ?? ''} onChange={(v) => onChange({ yes_score: v === '' ? null : Number(v) })} />
          <NumberInput label={t('questionnaires.editor.noScore')} w={140} disabled={ro} value={q.no_score ?? ''} onChange={(v) => onChange({ no_score: v === '' ? null : Number(v) })} />
        </Group>
      )}
      {q.type === 'number' && (
        <Group>
          <NumberInput label={t('questionnaires.editor.min')} w={130} disabled={ro} value={q.min ?? ''} onChange={(v) => onChange({ min: v === '' ? null : Number(v) })} />
          <NumberInput label={t('questionnaires.editor.max')} w={130} disabled={ro} value={q.max ?? ''} onChange={(v) => onChange({ max: v === '' ? null : Number(v) })} />
        </Group>
      )}
      {q.type === 'scale' && (
        <Stack gap="xs">
          <Group>
            <NumberInput label={t('questionnaires.editor.min')} w={110} disabled={ro} allowDecimal={false} value={q.scale?.min ?? 1} onChange={(v) => onChange({ scale: { ...(q.scale ?? { min: 1, max: 5 }), min: Number(v) } })} />
            <NumberInput label={t('questionnaires.editor.max')} w={110} disabled={ro} allowDecimal={false} value={q.scale?.max ?? 5} onChange={(v) => onChange({ scale: { ...(q.scale ?? { min: 1, max: 5 }), max: Number(v) } })} />
          </Group>
          <LabelFields label={t('questionnaires.editor.minLabel')} value={q.scale?.min_label} onChange={(v) => onChange({ scale: { ...(q.scale ?? { min: 1, max: 5 }), min_label: v } })} />
          <LabelFields label={t('questionnaires.editor.maxLabel')} value={q.scale?.max_label} onChange={(v) => onChange({ scale: { ...(q.scale ?? { min: 1, max: 5 }), max_label: v } })} />
          <Text size="xs" c="dimmed">{t('questionnaires.editor.scaleScoreHelp')}</Text>
        </Stack>
      )}
      {q.type === 'attachment' && (
        <NumberInput label={t('questionnaires.editor.maxFiles')} w={170} min={1} max={10} disabled={ro} value={q.max_files ?? 5} onChange={(v) => onChange({ max_files: Number(v) || 5 })} />
      )}
      {(!ro || q.show_if) && <ConditionEditor title={t('questionnaires.cond.questionShowIf')} value={q.show_if} available={available} onChange={(c) => onChange({ show_if: c })} />}
    </Stack>
  )
}

function OutcomeEditor({ s, ro, edit, all }: { s: Structure; ro: boolean; edit: (fn: (x: Structure) => Structure) => void; all: Question[] }) {
  const { t } = useTranslation()
  const out = s.outcome ?? {}
  const bands = out.bands ?? []
  const rules = out.rules ?? []
  const setOut = (patch: Partial<NonNullable<Structure['outcome']>>) => edit((x) => ({ ...x, outcome: { ...(x.outcome ?? {}), ...patch } }))
  const setBand = (i: number, patch: Partial<Band>) => setOut({ bands: bands.map((b, j) => (j === i ? { ...b, ...patch } : b)) })
  return (
    <Stack gap="lg">
      <Stack gap="xs">
        <Title order={5}>{t('questionnaires.editor.rules')}</Title>
        <Text size="sm" c="dimmed">{t('questionnaires.editor.rulesHelp')}</Text>
        {rules.map((r, i) => (
          <Paper key={i} withBorder p="sm" radius="md">
            <Stack gap="xs">
              <ConditionEditor title={t('questionnaires.editor.ruleWhen')} value={r.when} available={all} onChange={(c) => c && setOut({ rules: rules.map((x, j) => (j === i ? { ...x, when: c } : x)) })} />
              <Group align="flex-end">
                <TextInput label={t('questionnaires.editor.outcomeCode')} size="xs" w={140} disabled={ro} value={r.code} onChange={(e) => setOut({ rules: rules.map((x, j) => (j === i ? { ...x, code: e.currentTarget.value } : x)) })} />
                <TextInput label={t('questionnaires.editor.outcomeLabel') + ' (IT)'} size="xs" disabled={ro} value={r.label?.it ?? ''} onChange={(e) => setOut({ rules: rules.map((x, j) => (j === i ? { ...x, label: { ...x.label, it: e.currentTarget.value } } : x)) })} />
                <TextInput label={t('questionnaires.editor.outcomeLabel') + ' (EN)'} size="xs" disabled={ro} value={r.label?.en ?? ''} onChange={(e) => setOut({ rules: rules.map((x, j) => (j === i ? { ...x, label: { ...x.label, en: e.currentTarget.value } } : x)) })} />
                {!ro && <ActionIcon variant="subtle" color="red" aria-label={t('questionnaires.editor.remove')} onClick={() => setOut({ rules: rules.filter((_, j) => j !== i) })}><IconTrash size={14} /></ActionIcon>}
              </Group>
            </Stack>
          </Paper>
        ))}
        {!ro && <Group><Button size="xs" variant="light" disabled={all.length === 0} onClick={() => setOut({ rules: [...rules, { when: { all: [{ q: all[0].code, op: 'eq', value: '' }] }, code: '', label: { it: '' } }] })}>{t('questionnaires.editor.addRule')}</Button></Group>}
      </Stack>
      <Stack gap="xs">
        <Title order={5}>{t('questionnaires.editor.bands')}</Title>
        <Text size="sm" c="dimmed">{t('questionnaires.editor.bandsHelp')}</Text>
        {bands.map((b, i) => (
          <Group key={i} align="flex-end" gap="xs" wrap="wrap">
            <NumberInput label={t('questionnaires.editor.from')} size="xs" w={90} disabled={ro} value={b.min} onChange={(v) => setBand(i, { min: Number(v) })} />
            <NumberInput label={t('questionnaires.editor.to')} size="xs" w={90} disabled={ro} value={b.max} onChange={(v) => setBand(i, { max: Number(v) })} />
            <TextInput label={t('questionnaires.editor.outcomeCode')} size="xs" w={140} disabled={ro} value={b.code} onChange={(e) => setBand(i, { code: e.currentTarget.value })} />
            <TextInput label={t('questionnaires.editor.outcomeLabel') + ' (IT)'} size="xs" disabled={ro} value={b.label?.it ?? ''} onChange={(e) => setBand(i, { label: { ...b.label, it: e.currentTarget.value } })} />
            <TextInput label={t('questionnaires.editor.outcomeLabel') + ' (EN)'} size="xs" disabled={ro} value={b.label?.en ?? ''} onChange={(e) => setBand(i, { label: { ...b.label, en: e.currentTarget.value } })} />
            {!ro && <ActionIcon variant="subtle" color="red" aria-label={t('questionnaires.editor.remove')} onClick={() => setOut({ bands: bands.filter((_, j) => j !== i) })}><IconTrash size={14} /></ActionIcon>}
          </Group>
        ))}
        {!ro && <Group><Button size="xs" variant="light" onClick={() => setOut({ bands: [...bands, { min: bands.length ? bands[bands.length - 1].max + 1 : 0, max: bands.length ? bands[bands.length - 1].max + 10 : 10, code: '', label: { it: '' } }] })}>{t('questionnaires.editor.addBand')}</Button></Group>}
      </Stack>
      <Stack gap="xs">
        <Title order={5}>{t('questionnaires.editor.target')}</Title>
        <Text size="sm" c="dimmed">{t('questionnaires.editor.targetHelp')}</Text>
        <Group>
          <TextInput label={t('questionnaires.editor.targetEntity')} size="xs" disabled={ro} value={out.target?.entity ?? ''} placeholder="contract"
            onChange={(e) => { const entity = e.currentTarget.value; setOut({ target: entity || out.target?.field ? { entity, field: out.target?.field ?? '' } : null }) }} />
          <TextInput label={t('questionnaires.editor.targetField')} size="xs" disabled={ro} value={out.target?.field ?? ''} placeholder="supply_classification"
            onChange={(e) => { const field = e.currentTarget.value; setOut({ target: field || out.target?.entity ? { entity: out.target?.entity ?? '', field } : null }) }} />
        </Group>
      </Stack>
    </Stack>
  )
}
