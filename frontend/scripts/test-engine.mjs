// Esegue i casi condivisi con il backend (backend/tests/data/questionnaire_cases.json) sul motore TypeScript.
// Uso: npm run test:engine  (richiede Node ≥ 22.6: toglie i tipi al volo)
import { readFileSync } from 'node:fs'
import { evaluate } from '../src/components/questionnaires/engine.ts'

const data = JSON.parse(readFileSync(new URL('../../backend/tests/data/questionnaire_cases.json', import.meta.url), 'utf8'))
let failed = 0
const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b)
for (const c of data.cases) {
  const struct = { ...structuredClone(data.structure), ...(c.struct_patch ?? {}) }
  const r = evaluate(struct, c.answers)
  const e = c.expect
  const bad = []
  if ('visible_questions' in e && !eq(r.visible_questions, e.visible_questions)) bad.push(['visible_questions', r.visible_questions])
  if ('visible_sections' in e && !eq(r.visible_sections, e.visible_sections)) bad.push(['visible_sections', r.visible_sections])
  if ('answers' in e && !eq(r.answers, e.answers)) bad.push(['answers', r.answers])
  for (const k of ['score', 'max']) if (k in e && r[k] !== e[k]) bad.push([k, r[k]])
  if ('outcome' in e && (r.outcome?.code ?? null) !== e.outcome) bad.push(['outcome', r.outcome])
  if ('source' in e && r.outcome?.source !== e.source) bad.push(['source', r.outcome?.source])
  if (bad.length) { failed++; console.error('✗', c.name, JSON.stringify(bad)) } else console.log('✓', c.name)
}
if (failed) { console.error(`${failed} casi falliti`); process.exit(1) }
console.log(`${data.cases.length} casi ok`)
