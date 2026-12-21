import { Button, Group, Select, Stack, Text, Title } from '@mantine/core'
import { IconDownload } from '@tabler/icons-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useMeta } from '../../meta'
import { EntityPage } from '../entity/EntityPage'

/** Registro delle violazioni (art. 33.5): tutte, anche quelle non notificate; export Excel per anno. */
export function BreachRegister() {
  const { t } = useTranslation()
  const meta = useMeta().data?.find((m) => m.key === 'data_breach')
  const now = new Date().getFullYear()
  const [year, setYear] = useState<string | null>(String(now))
  const [error, setError] = useState(false)
  if (!meta) return null
  const download = async () => {
    const res = await fetch(`/api/privacy/breach-register/export/${year ? `?year=${year}` : ''}`, { credentials: 'same-origin' })
    if (!res.ok) return setError(true)
    setError(false)
    const url = URL.createObjectURL(await res.blob())
    const a = document.createElement('a')
    a.href = url; a.download = `registro-violazioni${year ? `-${year}` : ''}.xlsx`; a.click(); URL.revokeObjectURL(url)
  }
  const q = year ? `&f.awareness_at__gte=${year}-01-01T00:00:00%2B00:00&f.awareness_at__lte=${year}-12-31T23:59:59%2B00:00` : ''
  return (
    <Stack>
      <Stack gap={2}>
        <Title order={3}>{t('privacy.registerTitle')}</Title>
        <Text size="sm" c="dimmed" maw={760}>{t('privacy.registerHelp')}</Text>
      </Stack>
      <Group align="flex-end">
        <Select label={t('privacy.year')} clearable w={160} value={year} onChange={setYear} data={Array.from({ length: 8 }, (_, i) => String(now - i))} />
        {meta.permissions.includes('export') && <Button variant="default" leftSection={<IconDownload size={16} />} onClick={() => void download()}>{t('privacy.exportRegister')}</Button>}
        {error && <Text size="sm" c="red" role="alert">{t('errors.permission_denied')}</Text>}
      </Group>
      <EntityPage key={year ?? 'all'} meta={meta} embedded extraQuery={q} />
    </Stack>
  )
}
