import { Alert, Box, Button, Center, Group, Loader, Modal, Paper, PinInput, Stack, Text, Title } from '@mantine/core'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useParams } from 'react-router-dom'
import { ApiError } from '../../api'
import { errorMessage } from '../../errors'
import { BrandMark } from '../Brand'
import { ColorSchemeToggle } from '../ColorSchemeToggle'
import { QuestionnaireForm, type FileApi } from '../questionnaires/QuestionnaireForm'
import { validateAnswers, type Answers, type Structure } from '../questionnaires/engine'
import { Notice } from '../ui/Notice'
import { SegmentedControl } from '@mantine/core'

/** Chiamate al portale: solo `/api/portal/…`, con credenziali proprie (cookie dedicato) e l'intestazione anti-CSRF. */
async function portal<T = unknown>(path: string, opts: { method?: string; body?: unknown; form?: FormData } = {}): Promise<T> {
  const method = opts.method ?? 'GET'
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (method !== 'GET') headers['X-GRC-Portal'] = '1'
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json'
  const res = await fetch(`/api/portal${path}`, { method, headers, credentials: 'same-origin', body: opts.form ?? (opts.body !== undefined ? JSON.stringify(opts.body) : undefined) })
  const data = await res.json().catch(() => null)
  if (!res.ok) throw new ApiError(res.status, (data && data.code) || 'unknown_error', data)
  return data as T
}

interface PState { state: 'ready' | 'code_required'; contact: string; language: string; otp_minutes: number }
interface PForm {
  intro: { it: string; en: string }; header: { subject: string; contract: string }; due_date: string | null; template: { name: string }
  structure: Structure; answers: Answers; version: number; status: string; editable: boolean; review_comments: Record<string, string>
}

function PortalShell({ children }: { children: React.ReactNode }) {
  const { i18n, t } = useTranslation()
  return (
    <Box mih="100vh">
      <Group justify="space-between" p="md" component="header" style={{ borderBottom: '1px solid var(--grace-border)' }}>
        <BrandMark />
        <Group gap="sm">
          <SegmentedControl size="xs" aria-label={t('common.language')} value={i18n.resolvedLanguage === 'en' ? 'en' : 'it'} onChange={(l) => void i18n.changeLanguage(l)} data={[{ value: 'it', label: 'IT' }, { value: 'en', label: 'EN' }]} />
          <ColorSchemeToggle />
        </Group>
      </Group>
      <Box component="main" maw={860} mx="auto" p="md" py="xl">{children}</Box>
    </Box>
  )
}

/** Portale fornitori: accesso con link personale + codice monouso, poi il solo questionario. Nessun login GRaCe. */
export function PortalPage() {
  const { token = '' } = useParams()
  const { t, i18n } = useTranslation()
  const [phase, setPhase] = useState<'loading' | 'invalid' | 'unavailable' | 'code' | 'form'>('loading')
  const [info, setInfo] = useState<PState | null>(null)
  const [unavailable, setUnavailable] = useState('expired')
  const started = useRef(false)

  const requestCode = async () => { await portal(`/access/${token}/code/`, { method: 'POST', body: {} }) }
  useEffect(() => {
    if (started.current) return
    started.current = true
    portal<PState>(`/access/${token}/`).then(async (s) => {
      setInfo(s)
      if (s.language === 'it' || s.language === 'en') void i18n.changeLanguage(s.language)
      if (s.state === 'ready') return setPhase('form')
      setPhase('code')
      try { await requestCode() } catch { /* il pulsante «invia di nuovo» gestisce l'errore */ }
    }).catch((e) => {
      if (e instanceof ApiError && e.status === 410) { setUnavailable(String((e.data as { state?: string })?.state ?? 'expired')); setPhase('unavailable') } else setPhase('invalid')
    })
  }, [token, i18n])

  if (phase === 'loading') return <PortalShell><Center><Loader /></Center></PortalShell>
  if (phase === 'invalid') return <PortalShell><Notice tone="warn" role="alert"><Title order={4}>{t('portal.invalidTitle')}</Title><Text size="sm">{t('portal.invalidText')}</Text></Notice></PortalShell>
  if (phase === 'unavailable') return <PortalShell><Notice tone="warn" role="alert"><Title order={4}>{t(`portal.unavailable.${unavailable}.title`, { defaultValue: t('portal.unavailable.expired.title') })}</Title><Text size="sm">{t(`portal.unavailable.${unavailable}.text`, { defaultValue: t('portal.unavailable.expired.text') })}</Text></Notice></PortalShell>
  if (phase === 'code' && info) return <PortalShell><CodeStep token={token} contact={info.contact} minutes={info.otp_minutes} resend={requestCode} onVerified={() => setPhase('form')} /></PortalShell>
  return <PortalShell><PortalForm onExpired={() => { started.current = false; setPhase('loading'); window.location.reload() }} /></PortalShell>
}

function CodeStep({ token, contact, minutes, resend, onVerified }: { token: string; contact: string; minutes: number; resend: () => Promise<void>; onVerified: () => void }) {
  const { t } = useTranslation()
  const [code, setCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [wait, setWait] = useState(60)
  useEffect(() => { if (wait <= 0) return; const id = window.setTimeout(() => setWait((w) => w - 1), 1000); return () => window.clearTimeout(id) }, [wait])
  const verify = async () => {
    setBusy(true); setError(null)
    try { await portal(`/access/${token}/verify/`, { method: 'POST', body: { code } }); onVerified() } catch (e) { setError(errorMessage(t, e)) } finally { setBusy(false) }
  }
  return (
    <Paper withBorder p="xl" radius="md" maw={480} mx="auto">
      <form onSubmit={(e) => { e.preventDefault(); if (code.length === 6) void verify() }}>
        <Stack gap="md">
          <Title order={3}>{t('portal.codeTitle')}</Title>
          <Text size="sm">{t('portal.codeText', { contact, minutes })}</Text>
          <PinInput length={6} type="number" oneTimeCode inputMode="numeric" aria-label={t('portal.codeLabel')} value={code} onChange={setCode} autoFocus />
          {error && <Alert color="red" role="alert">{error}</Alert>}
          <Group>
            <Button type="submit" loading={busy} disabled={code.length !== 6}>{t('portal.verify')}</Button>
            <Button variant="subtle" disabled={wait > 0} onClick={() => { setWait(60); setError(null); resend().catch((e) => setError(errorMessage(t, e))) }}>
              {wait > 0 ? t('portal.resendIn', { seconds: wait }) : t('portal.resend')}
            </Button>
          </Group>
        </Stack>
      </form>
    </Paper>
  )
}

function PortalForm({ onExpired }: { onExpired: () => void }) {
  const { t, i18n } = useTranslation()
  const [data, setData] = useState<PForm | null>(null)
  const [answers, setAnswers] = useState<Answers>({})
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')
  const [error, setError] = useState<string | null>(null)
  const [serverErrors, setServerErrors] = useState<Record<string, string>>({})
  const [confirm, setConfirm] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const version = useRef(0)
  const timer = useRef<number | null>(null)
  const dirty = useRef(false)

  const load = async () => {
    try {
      const d = await portal<PForm>('/q/')
      setData(d); setAnswers(d.answers); version.current = d.version; dirty.current = false
    } catch (e) { if (e instanceof ApiError && e.status === 401) onExpired(); else setError(errorMessage(t, e)) }
  }
  useEffect(() => { void load() }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const save = async (a: Answers) => {
    setSaveState('saving')
    try {
      const r = await portal<{ version: number }>('/q/', { method: 'PATCH', body: { answers: a, version: version.current } })
      version.current = r.version; setSaveState('saved'); setError(null); return true
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) { onExpired(); return false }
      setSaveState('error'); setError(errorMessage(t, e)); return false
    }
  }
  const change = (code: string, v: unknown) => {
    const next = { ...answers, [code]: v }
    setAnswers(next); dirty.current = true
    if (timer.current) window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => { void save(next).then((ok) => { if (ok) dirty.current = false }) }, 900)
  }
  const files: FileApi = useMemo(() => ({
    upload: async (f) => { const fd = new FormData(); fd.append('file', f); return portal<{ id: string; name: string }>('/q/files/', { method: 'POST', form: fd }) },
    href: (id) => `/api/portal/q/files/${id}/`,
  }), [])
  const submit = async () => {
    setSubmitting(true); setError(null)
    if (timer.current) window.clearTimeout(timer.current)
    try {
      if (dirty.current && !(await save(answers))) return
      dirty.current = false
      await portal('/q/submit/', { method: 'POST', body: {} })
      setConfirm(false); await load()
    } catch (e) {
      if (e instanceof ApiError && e.code === 'answers_invalid') {
        const list = ((e.data as { errors?: { question: string; code: string }[] })?.errors ?? [])
        setServerErrors(Object.fromEntries(list.map((x) => [x.question, t(`errors.${x.code}`, { defaultValue: x.code })])))
      }
      setConfirm(false); setError(errorMessage(t, e))
    } finally { setSubmitting(false) }
  }
  if (!data) return error ? <Alert color="red" role="alert">{error}</Alert> : <Center><Loader /></Center>
  const intro = (i18n.resolvedLanguage === 'en' ? data.intro.en : data.intro.it) || data.intro.it || data.intro.en
  const clientErrors = Object.fromEntries(validateAnswers(data.structure, answers, false).map((x) => [x.question, t(`errors.${x.code}`, { defaultValue: x.code })]))
  const errors = { ...serverErrors, ...clientErrors }
  const due = data.due_date ? new Date(`${data.due_date}T00:00:00`).toLocaleDateString(i18n.resolvedLanguage) : null
  return (
    <Stack gap="lg">
      <Stack gap={4}>
        <Title order={2}>{data.template.name}</Title>
        <Text size="sm" c="dimmed">{t('portal.subject')}: <b>{data.header.subject}</b>{due && <> · {t('portal.due', { date: due })}</>}</Text>
      </Stack>
      {intro && <Paper withBorder p="md" radius="md"><Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>{intro}</Text></Paper>}
      {data.status === 'submitted' || data.status === 'in_review' || data.status === 'approved'
        ? <Notice tone="ok" role="status"><Text fw={600}>{t('portal.submittedTitle')}</Text><Text size="sm">{t('portal.submittedText')}</Text></Notice>
        : data.status === 'rejected' ? <Notice tone="warn" role="status">{t('portal.rejected')}</Notice>
        : Object.keys(data.review_comments).length > 0 && <Notice tone="warn" role="status">{t('portal.reopened')}</Notice>}
      {error && <Alert color="red" role="alert">{error}</Alert>}
      <Paper withBorder p="lg" radius="md">
        <QuestionnaireForm structure={data.structure} answers={answers} readOnly={!data.editable} errors={errors} comments={data.review_comments} onChange={change} files={files} />
      </Paper>
      {data.editable && (
        <Group justify="space-between">
          <Text size="xs" c="dimmed" role="status">{t(`questionnaires.save.${saveState}`)}</Text>
          <Button onClick={() => setConfirm(true)}>{t('portal.submit')}</Button>
        </Group>
      )}
      <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened={confirm} onClose={() => setConfirm(false)} title={t('portal.confirmTitle')} centered>
        <Text size="sm">{t('portal.confirmText')}</Text>
        <Group justify="flex-end" mt="md">
          <Button variant="default" onClick={() => setConfirm(false)}>{t('common.cancel')}</Button>
          <Button loading={submitting} onClick={() => void submit()}>{t('portal.confirmSubmit')}</Button>
        </Group>
      </Modal>
    </Stack>
  )
}
