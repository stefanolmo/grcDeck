import { Text } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { levelOf, RISK_TONE } from './Risk'

/** Matrice 5×5 probabilità × impatto. Ogni cella riporta il punteggio (non solo il colore). Usata come modello per il modulo Rischi. */
export function RiskMatrix() {
  const { t } = useTranslation()
  const rows = [5, 4, 3, 2, 1]
  const cols = [1, 2, 3, 4, 5]
  return (
    <div role="table" aria-label={t('risk.matrix')}>
      <div className="grace-matrix">
        <span />
        {cols.map((i) => <Text key={i} size="xs" c="dimmed" ta="center">{i}</Text>)}
        {rows.map((p) => (
          <div key={p} style={{ display: 'contents' }} role="row">
            <Text size="xs" c="dimmed" ta="right" pr={4}>{p}</Text>
            {cols.map((i) => {
              const level = levelOf(p * i)
              return (
                <div key={i} className="grace-matrix-cell" data-tone={RISK_TONE[level]} role="cell"
                  title={`${t('risk.probability')} ${p} × ${t('risk.impact')} ${i} = ${p * i} (${t(`risk.level.${level}`)})`}>
                  {p * i}
                </div>
              )
            })}
          </div>
        ))}
      </div>
      <Text size="xs" c="dimmed" mt={6}>{t('risk.probability')} ↑ · {t('risk.impact')} →</Text>
    </div>
  )
}
