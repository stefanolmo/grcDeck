import { Button, Group, Stack, Text } from '@mantine/core'
import { IconInbox } from '@tabler/icons-react'
import type { ReactNode } from 'react'

/** Stato vuoto: dice cosa manca e cosa fare. Mai solo «Nessun elemento». */
export function EmptyState({ icon, title, text, actions }: {
  icon?: ReactNode // se manca, icona generica
  title: string
  text?: string
  actions?: { label: string; onClick: () => void; primary?: boolean }[]
}) {
  return (
    <Stack align="center" gap="xs" py="xl" px="md" maw={440} mx="auto" ta="center">
      <div data-tone="neutral" style={{ display: 'grid', placeItems: 'center', width: 48, height: 48, borderRadius: 12,
        background: 'var(--bg)', color: 'var(--fg)' }}>
        {icon ?? <IconInbox size={22} stroke={1.6} />}
      </div>
      <Text fw={600} fz="md">{title}</Text>
      {text && <Text size="sm" c="dimmed">{text}</Text>}
      {actions && actions.length > 0 && (
        <Group gap="xs" mt={4} justify="center">
          {actions.map((a) => (
            <Button key={a.label} size="xs" variant={a.primary ? 'filled' : 'default'} onClick={a.onClick}>{a.label}</Button>
          ))}
        </Group>
      )}
    </Stack>
  )
}
