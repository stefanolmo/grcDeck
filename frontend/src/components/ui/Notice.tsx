import type { ReactNode } from 'react'
import type { Tone } from './StatusChip'

/** Avviso con i colori di stato del tema (contrasto verificato nei token `--tone-*`); il colore non basta: serve sempre il testo. */
export function Notice({ tone = 'warn', role, children }: { tone?: Tone; role?: 'status' | 'alert'; children: ReactNode }) {
  return <div className="grace-notice" data-tone={tone} role={role}>{children}</div>
}
