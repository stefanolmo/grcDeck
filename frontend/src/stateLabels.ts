import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import i18n from './i18n'
import { api, type Labels } from './api'

type StateLabels = Record<string, Record<string, Labels>>

// Testi originali (dalla traduzione) sostituiti dalle etichette del builder di workflow: servono per ripristinarli.
const originals = new Map<string, unknown>()

function apply(labels: StateLabels) {
  for (const [path, value] of originals) {
    const [lng, key] = path.split('|')
    i18n.addResource(lng, 'translation', key, value as string)
  }
  originals.clear()
  for (const [entity, states] of Object.entries(labels)) {
    for (const [state, lab] of Object.entries(states)) {
      for (const lng of ['it', 'en'] as const) {
        const text = lab[lng] || lab.it
        if (!text) continue
        const key = `states.${entity}.${state}`
        originals.set(`${lng}|${key}`, i18n.getResource(lng, 'translation', key))
        i18n.addResource(lng, 'translation', key, text)
      }
    }
  }
  void i18n.changeLanguage(i18n.language) // riesegue il rendering dei testi già mostrati
}

/** Carica le etichette degli stati personalizzate da Amministrazione → Workflow e le applica alle traduzioni. */
export function useStateLabels() {
  const q = useQuery({ queryKey: ['workflow-labels'], queryFn: () => api<StateLabels>('/workflows/labels/'), retry: false, staleTime: 60_000 })
  useEffect(() => {
    if (q.data) apply(q.data)
  }, [q.data])
}
