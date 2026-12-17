import { Group, Image, Text } from '@mantine/core'

/** Marchio + nome per l'header (il logo completo con payoff è solo per la schermata di login).
 *  In tema scuro si usa la variante schiarita (public/brand/*-dark.png, generata da scripts/make_dark_logos.py). */
export function BrandMark({ size = 30 }: { size?: number }) {
  return (
    <Group gap={8} wrap="nowrap">
      <Image src="/brand/grace-mark-128.png" alt="" h={size} w="auto" fit="contain" darkHidden />
      <Image src="/brand/grace-mark-128-dark.png" alt="" h={size} w="auto" fit="contain" lightHidden />
      <Text ff="Outfit, sans-serif" fw={700} fz={size * 0.75} lh={1}
        c="light-dark(var(--mantine-color-navy-6), var(--mantine-color-dark-0))">
        GRaCe
      </Text>
    </Group>
  )
}

/** Logo completo (scudo + GRaCe + Governance · Risk · Compliance), nelle due varianti di tema. */
export function BrandLogo({ width = 340 }: { width?: number }) {
  const alt = 'GRaCe — Governance · Risk · Compliance'
  return (
    <>
      <Image src="/brand/grace-logo-900.png" alt={alt} w={width} maw="100%" h="auto" darkHidden />
      <Image src="/brand/grace-logo-900-dark.png" alt={alt} w={width} maw="100%" h="auto" lightHidden />
    </>
  )
}
