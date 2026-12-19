// Motore dei questionari lato client: stesse regole di `backend/apps/questionnaires/engine.py`.
// Senza dipendenze, così gli stessi casi di prova (`backend/tests/data/questionnaire_cases.json`) girano
// sia in pytest sia con `npm run test:engine`. Se cambi una regola, cambiala in entrambi e aggiungi un caso.

export type Labels = { it?: string; en?: string }
export type Cond =
  | { all: Cond[] }
  | { any: Cond[] }
  | { q: string; op: 'eq' | 'in' | 'contains' | 'gt' | 'lt'; value: unknown }
export type QType = 'short_text' | 'long_text' | 'yes_no' | 'single_choice' | 'multi_choice' | 'number' | 'date' | 'scale' | 'attachment'
export interface Option { code: string; label?: Labels; score?: number | null }
export interface Question {
  code: string; type: QType; text?: Labels; help?: Labels; required?: boolean; weight?: number | null; show_if?: Cond | null
  options?: Option[]; yes_score?: number | null; no_score?: number | null; min?: number | null; max?: number | null
  scale?: { min: number; max: number; min_label?: Labels; max_label?: Labels; scores?: Record<string, number> }
  max_files?: number | null
}
export interface Section { code: string; title?: Labels; description?: Labels; show_if?: Cond | null; questions: Question[] }
export interface Band { min: number; max: number; code: string; label?: Labels }
export interface Rule { when: Cond; code: string; label?: Labels }
export interface Structure {
  scoring?: { mode?: 'sum' | 'weighted' }
  outcome?: { bands?: Band[]; rules?: Rule[]; target?: { entity: string; field: string } | null }
  sections: Section[]
}
export type Answers = Record<string, unknown>
export interface Outcome { code: string; label: Labels; source: 'rule' | 'band' }
export interface Evaluation {
  visible_sections: string[]; visible_questions: string[]; answers: Answers; score: number; max: number; outcome: Outcome | null
}

const isNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)
export const isEmpty = (v: unknown) => v === null || v === undefined || v === '' || (Array.isArray(v) && v.length === 0)

function same(a: unknown, b: unknown) {
  if (isNum(a) && isNum(b)) return a === b
  return typeof a === typeof b && a === b
}

export function evalCondition(c: Cond | null | undefined, answers: Answers): boolean {
  if (!c) return true
  if ('all' in c) return c.all.every((x) => evalCondition(x, answers))
  if ('any' in c) return c.any.some((x) => evalCondition(x, answers))
  const a = answers[c.q]
  if (isEmpty(a)) return false
  const v = c.value
  switch (c.op) {
    case 'eq': return Array.isArray(a) ? a.some((x) => same(x, v)) : same(a, v)
    case 'in': {
      const vals = Array.isArray(v) ? v : [v]
      return (Array.isArray(a) ? a : [a]).some((x) => vals.some((y) => same(x, y)))
    }
    case 'contains':
      if (Array.isArray(a)) return a.some((x) => same(x, v))
      return typeof a === 'string' && typeof v === 'string' && a.toLowerCase().includes(v.toLowerCase())
    case 'gt': return isNum(a) && isNum(v) && a > v
    case 'lt': return isNum(a) && isNum(v) && a < v
    default: return false
  }
}

export function visibility(s: Structure, answers: Answers) {
  const eff: Answers = {}
  const vs = new Set<string>()
  const vq = new Set<string>()
  for (const sec of s.sections ?? []) {
    if (!evalCondition(sec.show_if, eff)) continue
    vs.add(sec.code)
    for (const q of sec.questions ?? []) {
      if (evalCondition(q.show_if, eff)) {
        vq.add(q.code)
        if (answers[q.code] !== undefined && answers[q.code] !== null) eff[q.code] = answers[q.code]
      }
    }
  }
  return { vs, vq, eff }
}

function qScore(q: Question, v: unknown): number {
  if (isEmpty(v)) return 0
  switch (q.type) {
    case 'single_choice': return (q.options ?? []).find((o) => o.code === v)?.score ?? 0
    case 'multi_choice': {
      const sc = new Map((q.options ?? []).map((o) => [o.code, o.score ?? 0]))
      return (v as string[]).reduce((n, x) => n + (sc.get(x) ?? 0), 0)
    }
    case 'yes_no': return v ? (q.yes_score ?? 0) : (q.no_score ?? 0)
    case 'scale': {
      const scores = q.scale?.scores
      return scores ? (scores[String(v)] ?? 0) : (v as number)
    }
    default: return 0
  }
}

function qMax(q: Question): number {
  switch (q.type) {
    case 'single_choice': return Math.max(0, ...(q.options ?? []).map((o) => o.score ?? 0))
    case 'multi_choice': return (q.options ?? []).reduce((n, o) => n + Math.max(o.score ?? 0, 0), 0)
    case 'yes_no': return Math.max(q.yes_score ?? 0, q.no_score ?? 0)
    case 'scale': return q.scale?.scores ? Math.max(...Object.values(q.scale.scores)) : (q.scale?.max ?? 0)
    default: return 0
  }
}

const clean = (n: number) => { const r = Math.round(n * 1e6) / 1e6; return r }

export function evaluate(s: Structure, answers: Answers): Evaluation {
  const { vs, vq, eff } = visibility(s, answers)
  const weighted = (s.scoring?.mode ?? 'sum') === 'weighted'
  let total = 0
  let mx = 0
  for (const sec of s.sections ?? []) {
    for (const q of sec.questions ?? []) {
      if (!vq.has(q.code)) continue
      const w = weighted ? (q.weight ?? 1) : 1
      total += qScore(q, eff[q.code]) * w
      mx += qMax(q) * w
    }
  }
  const score = clean(total)
  let outcome: Outcome | null = null
  for (const r of s.outcome?.rules ?? []) {
    if (evalCondition(r.when, eff)) { outcome = { code: r.code, label: r.label ?? {}, source: 'rule' }; break }
  }
  if (!outcome) {
    const b = (s.outcome?.bands ?? []).find((x) => x.min <= score && score <= x.max)
    if (b) outcome = { code: b.code, label: b.label ?? {}, source: 'band' }
  }
  return {
    visible_sections: [...vs].sort(), visible_questions: [...vq].sort(), answers: eff, score, max: clean(mx), outcome,
  }
}

/** Errori per domanda nelle risposte (``complete``: all'invio le obbligatorie visibili devono avere risposta). */
export function validateAnswers(s: Structure, answers: Answers, complete: boolean): { question: string; code: string }[] {
  const out: { question: string; code: string }[] = []
  const { vq, eff } = visibility(s, answers)
  for (const sec of s.sections ?? []) {
    for (const q of sec.questions ?? []) {
      if (!vq.has(q.code)) continue
      const bad = checkAnswer(q, eff[q.code])
      if (bad) out.push({ question: q.code, code: bad })
      else if (complete && q.required && isEmpty(eff[q.code])) out.push({ question: q.code, code: 'answer_required' })
    }
  }
  return out
}

export function checkAnswer(q: Question, v: unknown): string | null {
  if (isEmpty(v)) return null
  switch (q.type) {
    case 'short_text': return typeof v === 'string' && v.length <= 500 ? null : 'answer_invalid'
    case 'long_text': return typeof v === 'string' && v.length <= 20000 ? null : 'answer_invalid'
    case 'yes_no': return typeof v === 'boolean' ? null : 'answer_invalid'
    case 'single_choice': return (q.options ?? []).some((o) => o.code === v) ? null : 'answer_invalid'
    case 'multi_choice': {
      const codes = new Set((q.options ?? []).map((o) => o.code))
      return Array.isArray(v) && v.every((x) => codes.has(x)) && new Set(v).size === v.length ? null : 'answer_invalid'
    }
    case 'number':
      if (!isNum(v)) return 'answer_invalid'
      return (q.min != null && v < q.min) || (q.max != null && v > q.max) ? 'answer_out_of_range' : null
    case 'date': return typeof v === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(v) && !Number.isNaN(Date.parse(v)) ? null : 'answer_invalid'
    case 'scale': return Number.isInteger(v) && q.scale && (v as number) >= q.scale.min && (v as number) <= q.scale.max ? null : 'answer_out_of_range'
    case 'attachment': return Array.isArray(v) && v.length <= (q.max_files ?? 5) ? null : 'answer_invalid'
    default: return null
  }
}

export const questionList = (s: Structure) => (s.sections ?? []).flatMap((x) => x.questions ?? [])
