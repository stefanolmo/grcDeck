import { useTranslation } from 'react-i18next'
import type { MachineDetail } from './types'

const NODE_W = 150
const NODE_H = 34
const GAP_X = 74
const GAP_Y = 22
const PAD = 16

/** Diagramma SVG degli stati: colonne per distanza dallo stato iniziale. È un complemento dell'elenco delle transizioni (stessi dati, accessibile). */
export function StateDiagram({ detail, stateLabel }: { detail: MachineDetail; stateLabel: (s: string) => string }) {
  const { t } = useTranslation()
  const depth = new Map<string, number>([[detail.initial, 0]])
  let grew = true
  while (grew) {
    grew = false
    for (const tr of detail.transitions) {
      const d = Math.min(...tr.sources.map((s) => depth.get(s) ?? Infinity))
      if (d !== Infinity && !depth.has(tr.to)) { depth.set(tr.to, d + 1); grew = true }
    }
  }
  const maxDepth = Math.max(0, ...depth.values())
  for (const s of detail.states) if (!depth.has(s)) depth.set(s, maxDepth + 1)
  const cols: string[][] = []
  for (const s of detail.states) (cols[depth.get(s)!] ??= []).push(s)
  const rows = Math.max(...cols.map((c) => c?.length ?? 0))
  const pos = new Map<string, { x: number; y: number }>()
  cols.forEach((c, i) => c?.forEach((s, j) => pos.set(s, { x: PAD + i * (NODE_W + GAP_X), y: PAD + j * (NODE_H + GAP_Y) })))
  const width = PAD * 2 + cols.length * NODE_W + (cols.length - 1) * GAP_X
  const height = PAD * 2 + rows * NODE_H + (rows - 1) * GAP_Y + 40

  const edges = detail.transitions.flatMap((tr) => tr.sources.map((s) => ({ tr, s })))
  return (
    <svg className="grace-graph static" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={t('workflows.diagramLabel', { count: detail.states.length })}
      style={{ maxWidth: Math.max(width, 480) }}>
      <defs>
        {(['info', 'warn', 'neutral'] as const).map((tone) => (
          <marker key={tone} id={`wf-arrow-${tone}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
            <path d="M0,0 L8,4 L0,8 z" className="arrow" data-tone={tone} />
          </marker>
        ))}
      </defs>
      {edges.map(({ tr, s }) => {
        const a = pos.get(s)!
        const b = pos.get(tr.to)!
        const off = !tr.effective.enabled
        const tone = off ? 'neutral' : (tr.effective.permission === 'approve' ? 'warn' : 'info')
        let d: string
        if (b.x > a.x) {
          const x1 = a.x + NODE_W, y1 = a.y + NODE_H / 2, x2 = b.x, y2 = b.y + NODE_H / 2
          d = `M${x1},${y1} C${x1 + GAP_X / 2 + 20},${y1} ${x2 - GAP_X / 2 - 20},${y2} ${x2},${y2}`
        } else {
          const x1 = a.x + NODE_W / 2, y1 = a.y + NODE_H, x2 = b.x + NODE_W / 2, y2 = b.y + NODE_H
          const dy = 28 + Math.abs(a.x - b.x) / 12
          d = `M${x1},${y1} C${x1},${y1 + dy} ${x2},${y2 + dy} ${x2},${y2}`
        }
        return (
          <g key={`${tr.key}-${s}`} data-tone={tone}>
            <path className="edge" d={d} strokeDasharray={off ? '4 4' : undefined} markerEnd={`url(#wf-arrow-${tone})`} />
          </g>
        )
      })}
      {detail.states.map((s) => {
        const p = pos.get(s)!
        const tone = s === detail.initial ? 'ok' : detail.locked_states.includes(s) ? 'neutral' : 'info'
        const text = stateLabel(s)
        return (
          <g key={s} className="node" data-tone={tone}>
            <title>{text}</title>
            <rect x={p.x} y={p.y} width={NODE_W} height={NODE_H} rx={17} />
            <text x={p.x + NODE_W / 2} y={p.y + NODE_H / 2 + 4} textAnchor="middle">{text.length > 20 ? `${text.slice(0, 19)}…` : text}</text>
          </g>
        )
      })}
    </svg>
  )
}
