import { useTranslation } from 'react-i18next'
import type { Relation, RelationItem } from '../../api'
import { useLabel } from '../../meta'
import type { Tone } from '../ui/StatusChip'

const W = 640
const H = 380
const CX = W / 2
const CY = H / 2
const MAX_NODES = 14
const PILL_W = 118
const PILL_H = 26
const TONE_CYCLE: Tone[] = ['info', 'ok', 'warn', 'high', 'neutral']

/** Taglia al centro: «Hypervisor ESX-01» e «…ESX-02» restano distinguibili (si perde la parte comune, non il suffisso). */
const cut = (s: string, n: number) => {
  if (s.length <= n) return s
  const keep = n - 1
  const tail = Math.min(6, Math.floor(keep * 0.4))
  return s.slice(0, keep - tail) + '…' + s.slice(s.length - tail)
}

interface Node { item: RelationItem; group: number; forward: boolean; hierarchical: boolean; x: number; y: number }

/** Mappa 1-hop: l'elemento al centro, i collegati attorno, raggruppati (e colorati) per tipo di collegamento.
 *  Complementa l'elenco sotto (stessi dati, accessibile da tastiera): nodi = link, Invio/clic apre l'elemento. */
export function RelationGraph({ centerName, centerId, relations, onOpen }: {
  centerName: string
  centerId: number
  relations: Relation[]
  onOpen: (item: RelationItem) => void
}) {
  const { t } = useTranslation()
  const label = useLabel()
  const flat = relations.flatMap((r, g) =>
    r.items.map((item) => ({ item, group: g, forward: r.forward, hierarchical: r.hierarchical })),
  )
  const shown = flat.slice(0, MAX_NODES)
  const n = shown.length
  if (n === 0) return null

  // Sull'ellisse; oltre 8 nodi si alternano due anelli per non sovrapporre le etichette.
  const nodes: Node[] = shown.map((s, i) => {
    const a = -Math.PI / 2 + (i * 2 * Math.PI) / n
    const inner = n > 8 && i % 2 === 1
    const rx = inner ? 175 : 245
    const ry = inner ? 100 : 150
    return { ...s, x: CX + rx * Math.cos(a), y: CY + ry * Math.sin(a) }
  })

  return (
    <svg className="grace-graph" viewBox={`0 0 ${W} ${H}`} role="group"
      aria-label={t('relations.graphLabel', { name: centerName })}>
      <defs>
        {TONE_CYCLE.map((tone) => (
          <marker key={tone} id={`arrow-${tone}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0,0 L8,4 L0,8 z" className="arrow" data-tone={tone} />
          </marker>
        ))}
      </defs>

      {nodes.map((nd, i) => {
        const tone = TONE_CYCLE[nd.group % TONE_CYCLE.length]
        // Gerarchie: freccia dal padre al figlio. Lato 'forward' = il centro è il padre.
        const arrow = nd.hierarchical ? (nd.forward ? { markerEnd: `url(#arrow-${tone})` } : { markerStart: `url(#arrow-${tone})` }) : {}
        return (
          <g key={`e${i}`} data-tone={tone}>
            <path className="edge" d={`M${CX},${CY} L${nd.x},${nd.y}`} {...arrow} />
          </g>
        )
      })}

      {nodes.map((nd, i) => {
        const tone = TONE_CYCLE[nd.group % TONE_CYCLE.length]
        const name = nd.item.name
        return (
          <g key={`n${i}`} className="node" data-tone={tone} role="link" tabIndex={0}
            aria-label={`${name} (#${nd.item.incremental_id})`}
            onClick={() => onOpen(nd.item)}
            onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onOpen(nd.item) } }}>
            <title>{`${name} (#${nd.item.incremental_id}) — ${label(relations[nd.group].labels)}`}</title>
            <rect x={nd.x - PILL_W / 2} y={nd.y - PILL_H / 2} width={PILL_W} height={PILL_H} rx={13} />
            <text x={nd.x} y={nd.y + 4} textAnchor="middle">{cut(name, 16)}</text>
          </g>
        )
      })}

      <g className="node center" aria-hidden>
        <rect x={CX - 78} y={CY - 19} width={156} height={38} rx={19} />
        <text x={CX} y={CY + 5} textAnchor="middle">{cut(`#${centerId} ${centerName}`, 20)}</text>
      </g>
    </svg>
  )
}

export { MAX_NODES, TONE_CYCLE }
