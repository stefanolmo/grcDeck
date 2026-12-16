import { Alert, Stack, Title } from '@mantine/core'
import { IconHammer } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'

/** Segnaposto di una sezione ancora da implementare. */
export function Section({ moduleKey }: { moduleKey: string }) {
  const { t } = useTranslation()
  return (
    <Stack>
      <Title order={2}>{t(`modules.${moduleKey}`)}</Title>
      <Alert icon={<IconHammer size={18} />} title={t('section.comingSoon')} color="gray" maw={560}>
        {t('section.comingSoonText')}
      </Alert>
    </Stack>
  )
}
