import { Stack, Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { useCatalog } from '../../catalogs'
import { useLabel } from '../../meta'
import type { Band, Cell } from './types'

/** Matrice probabilità × impatto con il numero di rischi per cella (il colore è sempre accompagnato dal punteggio e dal conteggio). */
export function HeatMatrix({ title, cells, probability, impact, bands }: {
  title: string; cells: Cell[]; probability: { code: string; value: number }[]; impact: { code: string; value: number }[]; bands: Band[]
}) {
  const { t } = useTranslation()
  const label = useLabel()
  const prob = useCatalog('probability_scale', false)
  const imp = useCatalog('impact_scale', false)
  const lab = (items: { code: string; labels: Record<string, string | undefined> }[] | undefined, code: string) => label(items?.find((i) => i.code === code)?.labels, code)
  const toneOf = (score: number) => bands.find((b) => score >= b.min && score <= b.max)?.tone ?? 'neutral'
  const P = [...probability].sort((a, b) => a.value - b.value)
  const I = [...impact].sort((a, b) => b.value - a.value)
  return (
    <Stack gap={4}>
      <Text fw={600} size="sm">{title}</Text>
      <table className="grace-heat">
        <caption className="grace-sr">{title}</caption>
        <thead>
          <tr><td />{P.map((p) => <th key={p.code} scope="col"><Text size="xs" c="dimmed" ta="center">{lab(prob.data?.items, p.code)}</Text></th>)}</tr>
        </thead>
        <tbody>
          {I.map((i) => (
            <tr key={i.code}>
              <th scope="row"><Text size="xs" c="dimmed" ta="right" pr={4}>{lab(imp.data?.items, i.code)}</Text></th>
              {P.map((p) => {
                const score = p.value * i.value
                const n = cells.find((c) => c.probability === p.code && c.impact === i.code)?.count ?? 0
                return (
                  <td key={p.code}>
                    <div className="grace-matrix-cell" data-tone={toneOf(score)} title={`${lab(prob.data?.items, p.code)} × ${lab(imp.data?.items, i.code)} = ${score}`}>
                      <span>{score}</span>{n > 0 && <strong aria-label={t('risk.countRisks', { count: n })}>{n}</strong>}
                    </div>
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </Stack>
  )
}
