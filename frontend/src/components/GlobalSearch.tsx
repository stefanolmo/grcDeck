import { ActionIcon, Kbd, Text, UnstyledButton } from '@mantine/core'
import { useDebouncedValue } from '@mantine/hooks'
import { Spotlight, spotlight, type SpotlightActionData, type SpotlightActionGroupData } from '@mantine/spotlight'
import { IconSearch } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { api, type ModuleItem, type SearchResult } from '../api'
import { ModuleIcon } from './icons'

const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform)

/** Campo di ricerca al centro dell'header: un riquadro ben visibile, non un'icona. Si apre anche con Ctrl/⌘ K. */
export function SearchField() {
  const { t } = useTranslation()
  return (
    <UnstyledButton className="grace-search-trigger" visibleFrom="sm" onClick={() => spotlight.open()} aria-label={t('search.open')}>
      <IconSearch size={18} stroke={2} className="grace-search-icon" aria-hidden />
      <Text span size="sm" className="grace-search-text">{t('search.short')}</Text>
      <Kbd size="xs">{isMac ? '⌘ K' : 'Ctrl K'}</Kbd>
    </UnstyledButton>
  )
}

/** Su schermi stretti la ricerca resta un pulsante con lo stesso riquadro, a destra nell'header. */
export function SearchIconButton() {
  const { t } = useTranslation()
  return (
    <ActionIcon className="grace-search-trigger grace-search-icon-button" variant="default" size="lg" hiddenFrom="sm"
      onClick={() => spotlight.open()} aria-label={t('search.open')}>
      <IconSearch size={18} stroke={2} className="grace-search-icon" />
    </ActionIcon>
  )
}

/** Ricerca globale: elementi (per nome o #id, solo i tipi che l'utente può vedere) e scorciatoie alle sezioni. */
export function GlobalSearch() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [query, setQuery] = useState('')
  const [debounced] = useDebouncedValue(query.trim(), 250)
  const modules = useQuery({ queryKey: ['modules'], queryFn: () => api<ModuleItem[]>('/modules') })
  const found = useQuery({
    queryKey: ['global-search', debounced],
    enabled: debounced.length >= 2,
    queryFn: () => api<{ results: SearchResult[] }>(`/search?q=${encodeURIComponent(debounced)}`),
  })

  const q = query.trim().toLowerCase()
  const actions: (SpotlightActionData | SpotlightActionGroupData)[] = []

  if (debounced.length >= 2 && found.data) {
    const byType = new Map<string, SearchResult[]>()
    for (const r of found.data.results) byType.set(r.type, [...(byType.get(r.type) ?? []), r])
    for (const [type, items] of byType) {
      actions.push({
        group: t(`entities.${type}`),
        actions: items.map((r) => ({
          id: `${type}:${r.id}`,
          label: r.name,
          rightSection: <Text span size="xs" c="dimmed">#{r.incremental_id}</Text>,
          onClick: () => navigate(`${r.path}?open=${r.id}`),
        })),
      })
    }
  }
  const sections = (modules.data ?? [])
    .filter((m) => !q || t(`modules.${m.key}`).toLowerCase().includes(q))
    .map((m) => ({
      id: `go:${m.key}`,
      label: t(`modules.${m.key}`),
      leftSection: <ModuleIcon name={m.icon} />,
      onClick: () => navigate(m.key === 'dashboard' ? '/' : m.path),
    }))
  if (sections.length) actions.push({ group: t('search.sections'), actions: sections })

  return (
    <Spotlight
      actions={actions}
      query={query}
      onQueryChange={setQuery}
      filter={(_, all) => all /* già filtrate: gli elementi dal server, le sezioni qui sopra */}
      shortcut={['mod + K']}
      clearQueryOnClose
      transitionProps={{ duration: 0 }} // il campo prende subito il focus: si può digitare subito dopo Ctrl+K
      highlightQuery
      limit={40}
      nothingFound={found.isFetching ? t('common.loading') : t('search.nothing')}
      searchProps={{
        leftSection: <IconSearch size={18} />,
        placeholder: t('search.placeholder'),
        'aria-label': t('search.placeholder'),
      }}
      scrollAreaProps={{ mah: 420 }}
    />
  )
}
