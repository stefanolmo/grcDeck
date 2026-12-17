// Dopo `vite build`: il CSS compilato non deve contenere i residui di light-dark() riscritta da Lightning CSS.
// Con lo schema di colore di Mantine quelle dichiarazioni risultano invalide in produzione (bordi/ombre spariti),
// mentre il server di sviluppo funziona: è un guasto che sfugge ai test su `npm run dev`.
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'

const dir = new URL('../dist/assets/', import.meta.url).pathname
const bad = []
for (const f of readdirSync(dir).filter((f) => f.endsWith('.css'))) {
  const css = readFileSync(join(dir, f), 'utf8')
  const n = (css.match(/--lightningcss-(light|dark)/g) ?? []).length
  if (n) bad.push(`${f}: ${n} occorrenze di --lightningcss-*`)
}
if (bad.length) {
  console.error('\n✗ CSS di produzione con light-dark() riscritta (non funziona con lo schema di Mantine):\n  ' + bad.join('\n  '))
  console.error('  Usa variabili per tema in src/global.css (:root / :root[data-mantine-color-scheme=\'dark\']) invece di light-dark().\n')
  process.exit(1)
}
console.log('✓ CSS di produzione: nessun residuo di light-dark()')
