import { ActionIcon, Button, Group, Indicator, Popover, ScrollArea, Stack, Text, Tooltip, UnstyledButton } from '@mantine/core'
import { IconBell } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'

interface Item { id: string; kind: string; title: string; body: string; link: string; created_at: string; read: boolean }
interface Data { unread: number; items: Item[] }

/** Campanella con le notifiche in-app (si aggiorna ogni minuto). */
export function NotificationBell() {
  const { t, i18n } = useTranslation()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const q = useQuery({ queryKey: ['notifications'], queryFn: () => api<Data>('/notifications/'), refetchInterval: 60_000 })
  const mark = useMutation({
    mutationFn: (body: { ids?: string[]; all?: boolean }) => api('/notifications/read/', { method: 'POST', body }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['notifications'] }),
  })
  const unread = q.data?.unread ?? 0
  const label = unread > 0 ? t('notifications.bellUnread', { count: unread }) : t('notifications.bell')
  const go = (n: Item) => {
    if (!n.read) mark.mutate({ ids: [n.id] })
    setOpen(false)
    if (n.link.startsWith('/')) navigate(n.link)
  }
  return (
    <Popover opened={open} onChange={setOpen} position="bottom-end" width={360} withArrow shadow="md">
      <Popover.Target>
        <Tooltip label={label}>
          <Indicator disabled={unread === 0} label={unread > 99 ? '99+' : unread} size={16} offset={4} color="red">
            <ActionIcon variant="default" size="lg" aria-label={label} onClick={() => setOpen((o) => !o)}>
              <IconBell size={18} stroke={1.6} />
            </ActionIcon>
          </Indicator>
        </Tooltip>
      </Popover.Target>
      <Popover.Dropdown p="xs">
        <Group justify="space-between" mb={4} px={4}>
          <Text fw={600} size="sm">{t('notifications.title')}</Text>
          {unread > 0 && <Button size="compact-xs" variant="subtle" onClick={() => mark.mutate({ all: true })}>{t('notifications.markAll')}</Button>}
        </Group>
        <ScrollArea.Autosize mah={380}>
          {(q.data?.items ?? []).length === 0 && <Text size="sm" c="dimmed" p="sm">{t('notifications.empty')}</Text>}
          <Stack gap={2}>
            {(q.data?.items ?? []).map((n) => (
              <UnstyledButton key={n.id} onClick={() => go(n)} p="xs" className="grace-notification" data-unread={!n.read || undefined}
                style={{ borderRadius: 6 }}>
                <Text size="sm" fw={n.read ? 400 : 600}>{n.title}</Text>
                {n.body && <Text size="xs" c="dimmed">{n.body}</Text>}
                <Text size="xs" c="dimmed">{new Date(n.created_at).toLocaleString(i18n.resolvedLanguage)}</Text>
              </UnstyledButton>
            ))}
          </Stack>
        </ScrollArea.Autosize>
      </Popover.Dropdown>
    </Popover>
  )
}
