import { Alert, Badge, Button, Center, Group, Loader, Modal, Paper, Stack, Text, Textarea, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useParams } from 'react-router-dom'
import { api, ApiError } from '../../api'
import { errorMessage } from '../../errors'
import { useLabel } from '../../meta'
import { Notice } from '../ui/Notice'
import { StatusChip } from '../ui/StatusChip'
import { evaluate, validateAnswers, type Answers, type Outcome, type Structure } from './engine'
import { QuestionnaireForm } from './QuestionnaireForm'

interface FormData {
  id: string; name: string; status: string; version: number; answers: Answers; review_comments: Record<string, string>
  score: number | null; max_score: number | null; outcome: Partial<Outcome> & { applied?: boolean }
  subject: { type: string; id: string }; template: { code: string; name: string; usage: string }
  template_version: { id: string; number: number }; structure: Structure; can_edit: boolean; can_review: boolean
}
const TONE: Record<string, 'neutral' | 'info' | 'warn' | 'ok' | 'critical'> = { draft: 'neutral', submitted: 'info', in_review: 'warn', approved: 'ok', rejected: 'critical' }

/** Compilazione e revisione di una risposta: salvataggio bozza automatico, invio, revisione con commenti per domanda. */
export function ResponsePage() {
  const { id = '' } = useParams()
  const { t } = useTranslation()
  const label = useLabel()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['qresponse', id], queryFn: () => api<FormData>(`/questionnaires/responses/${id}/form/`), retry: false })
  const [answers, setAnswers] = useState<Answers>({})
  const [comments, setComments] = useState<Record<string, string>>({})
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')
  const [serverErrors, setServerErrors] = useState<Record<string, string>>({})
  const [error, setError] = useState<string | null>(null)
  const [reject, setReject] = useState(false)
  const [note, setNote] = useState('')
  const version = useRef(0)
  const dirty = useRef(false)
  const timer = useRef<number | null>(null)
  const loaded = useRef<string | null>(null)

  useEffect(() => {
    if (q.data && loaded.current !== `${q.data.id}:${q.data.status}`) {
      loaded.current = `${q.data.id}:${q.data.status}`
      setAnswers(q.data.answers); setComments(q.data.review_comments); version.current = q.data.version; dirty.current = false
    }
  }, [q.data])

  const data = q.data
  const errMsg = (code: string) => t(`errors.${code}`, { defaultValue: code })
  const live = useMemo(() => (data ? evaluate(data.structure, answers) : null), [data, answers])

  const save = async (fields: Record<string, unknown>) => {
    setSaveState('saving')
    try {
      const r = await api<{ version: number }>(`/questionnaires/responses/${id}/`, { method: 'PATCH', body: { fields, version: version.current } })
      version.current = r.version; setSaveState('saved'); setError(null)
      return true
    } catch (e) {
      setSaveState('error'); setError(errorMessage(t, e)); return false
    }
  }
  const schedule = (fields: () => Record<string, unknown>) => {
    dirty.current = true
    if (timer.current) window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => { void save(fields()).then((ok) => { if (ok) dirty.current = false }) }, 900)
  }
  const flush = async () => {
    if (timer.current) window.clearTimeout(timer.current)
    if (dirty.current) {
      const ok = await save(data?.status === 'draft' ? { answers } : { review_comments: comments })
      if (!ok) return false
      dirty.current = false
    }
    return true
  }
  const move = useMutation({
    mutationFn: async (v: { to: string; note?: string }) => {
      if (!(await flush())) throw new Error('save')
      return api(`/questionnaires/responses/${id}/transition/`, { method: 'POST', body: { to: v.to, note: v.note ?? '' } })
    },
    onSuccess: () => { setServerErrors({}); setReject(false); setNote(''); loaded.current = null; void qc.invalidateQueries({ queryKey: ['qresponse', id] }); notifications.show({ color: 'green', message: t('transition.done') }) },
    onError: (e) => {
      if (e instanceof ApiError && e.code === 'answers_invalid') {
        const list = ((e.data as { errors?: { question: string; code: string }[] })?.errors ?? [])
        setServerErrors(Object.fromEntries(list.map((x) => [x.question, errMsg(x.code)])))
      }
      if (!(e instanceof Error && e.message === 'save')) setError(errorMessage(t, e))
    },
  })

  if (q.isLoading) return <Center><Loader /></Center>
  if (!data || !live) return <Notice tone="warn" role="alert">{t('errors.not_found')}</Notice>
  const editable = data.can_edit
  const clientErrors = Object.fromEntries(validateAnswers(data.structure, answers, false).map((x) => [x.question, errMsg(x.code)]))
  const errors = { ...serverErrors, ...clientErrors }
  const outcome = data.status === 'draft' ? live.outcome : (data.outcome as Outcome | null)
  const score = data.status === 'draft' ? live.score : data.score
  const maxScore = data.status === 'draft' ? live.max : data.max_score
  const actions = (() => {
    const out: { to: string; label: string; primary?: boolean; reject?: boolean }[] = []
    if (editable) out.push({ to: 'submitted', label: t('questionnaires.submit'), primary: true })
    if (data.status === 'rejected') out.push({ to: 'draft', label: t('questionnaires.reopen') })
    if (data.can_review && data.status === 'submitted') out.push({ to: 'in_review', label: t('questionnaires.startReview'), primary: true })
    if (data.can_review && data.status === 'in_review') out.push({ to: 'approved', label: t('questionnaires.approve'), primary: true }, { to: 'rejected', label: t('questionnaires.reject'), reject: true })
    return out
  })()
  return (
    <Stack gap="md" maw={860}>
      <Group justify="space-between" align="flex-start">
        <Stack gap={2}>
          <Title order={2}>{data.template.name}</Title>
          <Text size="sm" c="dimmed">{data.template.code} · {t('questionnaires.versionN', { n: data.template_version.number })}</Text>
        </Stack>
        <Group gap="sm">
          <StatusChip tone={TONE[data.status] ?? 'neutral'}>{t(`states.questionnaire_response.${data.status}`, { defaultValue: data.status })}</StatusChip>
          {editable && <Text size="xs" c="dimmed" role="status">{t(`questionnaires.save.${saveState}`)}</Text>}
        </Group>
      </Group>
      {data.status === 'rejected' && <Notice tone="warn" role="status">{t('questionnaires.rejectedNotice')}</Notice>}
      {data.status !== 'draft' && !data.can_review && <Notice tone="info" role="status">{t('questionnaires.lockedNotice')}</Notice>}
      {error && <Alert color="red" role="alert">{error}</Alert>}
      <Paper withBorder p="lg" radius="md">
        <QuestionnaireForm structure={data.structure} answers={answers} readOnly={!editable} errors={errors} comments={comments}
          onChange={(code, v) => { const next = { ...answers, [code]: v }; setAnswers(next); schedule(() => ({ answers: next })) }}
          onComment={data.can_review ? (code, text) => { const next = { ...comments, [code]: text }; if (!text.trim()) delete next[code]; setComments(next); schedule(() => ({ review_comments: next })) } : undefined} />
      </Paper>
      {(maxScore ?? 0) > 0 || outcome ? (
        <Paper withBorder p="md" radius="md">
          <Group gap="lg">
            {(maxScore ?? 0) > 0 && <Text size="sm">{t('questionnaires.score')}: <b>{score}</b> / {maxScore}</Text>}
            {outcome?.code && <Group gap={6}><Text size="sm">{t('questionnaires.outcome')}:</Text><Badge variant="light" color="grace" size="lg" radius="sm">{label(outcome.label, outcome.code)}</Badge></Group>}
            {data.outcome?.applied && <Text size="xs" c="dimmed">{t('questionnaires.outcomeApplied')}</Text>}
          </Group>
        </Paper>
      ) : null}
      {actions.length > 0 && (
        <Group justify="flex-end">
          {actions.map((a) => (
            <Button key={a.to} variant={a.primary ? 'filled' : 'default'} loading={move.isPending && move.variables?.to === a.to}
              onClick={() => (a.reject ? setReject(true) : move.mutate({ to: a.to }))}>{a.label}</Button>
          ))}
        </Group>
      )}
      <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened={reject} onClose={() => setReject(false)} title={t('questionnaires.reject')} centered>
        <Textarea label={t('transition.noteRequired')} required autosize minRows={2} value={note} onChange={(e) => setNote(e.currentTarget.value)} data-autofocus />
        <Group justify="flex-end" mt="md">
          <Button variant="default" onClick={() => setReject(false)}>{t('common.cancel')}</Button>
          <Button disabled={!note.trim()} loading={move.isPending} onClick={() => move.mutate({ to: 'rejected', note })}>{t('questionnaires.reject')}</Button>
        </Group>
      </Modal>
    </Stack>
  )
}
