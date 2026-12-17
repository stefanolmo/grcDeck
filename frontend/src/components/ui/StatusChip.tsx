import type { ReactNode } from 'react'

export type Tone = 'neutral' | 'info' | 'ok' | 'warn' | 'high' | 'critical'
export const TONES: Tone[] = ['neutral', 'info', 'ok', 'warn', 'high', 'critical']

/** Pallino colorato di un tono (per elenchi, selettori e legende). Sempre accompagnato da testo. */
export function ToneDot({ tone }: { tone: Tone }) {
  return <span className="grace-dot" data-tone={tone} aria-hidden />
}

/** Etichetta di stato: sfondo tenue + testo scuro + pallino. I colori sono token (global.css), mai hex locali. */
export function StatusChip({ tone = 'neutral', children, icon, size = 'md' }: {
  tone?: Tone
  children: ReactNode
  icon?: ReactNode
  size?: 'sm' | 'md'
}) {
  return (
    <span className="grace-chip" data-tone={tone} data-size={size}>
      {icon ?? <span className="grace-dot" aria-hidden />}
      {children}
    </span>
  )
}
