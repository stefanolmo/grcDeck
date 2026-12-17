import { useTranslation } from 'react-i18next'
import { StatusChip, type Tone } from './StatusChip'

export type RiskLevel = 'low' | 'medium' | 'high' | 'critical'
export const RISK_LEVELS: RiskLevel[] = ['low', 'medium', 'high', 'critical']

/** Livello di rischio → tono. Teal (basso) → ambra → arancio → cremisi: la luminosità scende al crescere del livello. */
export const RISK_TONE: Record<RiskLevel, Tone> = { low: 'ok', medium: 'warn', high: 'high', critical: 'critical' }

const COUNT: Record<RiskLevel, number> = { low: 1, medium: 2, high: 3, critical: 4 }

/** Da 1 a 4 barre piene: il livello si legge dalla forma anche senza vedere i colori. */
export function LevelBars({ level }: { level: RiskLevel }) {
  const n = COUNT[level]
  return (
    <svg className="grace-bars" width="14" height="12" viewBox="0 0 14 12" aria-hidden>
      {[0, 1, 2, 3].map((i) => (
        <rect key={i} x={i * 3.6} y={12 - (i + 1) * 3} width="2.6" height={(i + 1) * 3} rx="0.8"
          fill="currentColor" opacity={i < n ? 1 : 0.28} />
      ))}
    </svg>
  )
}

export function RiskLevelChip({ level }: { level: RiskLevel }) {
  const { t } = useTranslation()
  return (
    <span data-tone={RISK_TONE[level]} style={{ display: 'inline-flex' }}>
      <StatusChip tone={RISK_TONE[level]} icon={<LevelBars level={level} />}>{t(`risk.level.${level}`)}</StatusChip>
    </span>
  )
}

/** Punteggio probabilità × impatto → livello (soglie provvisorie: le definirà il modulo Rischi). */
export function levelOf(score: number): RiskLevel {
  return score <= 4 ? 'low' : score <= 9 ? 'medium' : score <= 16 ? 'high' : 'critical'
}
