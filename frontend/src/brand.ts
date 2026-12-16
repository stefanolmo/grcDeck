import { createTheme, type MantineColorsTuple } from '@mantine/core'

/** Palette di GRaCe, ricavata dal logo (public/brand). Non usare colori fuori da qui. */
export const brand = {
  navy: '#1c3860', // wordmark
  blue: '#2f63f7', // scudo, azione primaria
  teal: '#14948a', // scudo, accento
} as const

type RGB = [number, number, number]
const hex = (h: string): RGB => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)) as RGB
const toHex = (c: RGB) => '#' + c.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')
const mix = (a: RGB, b: RGB, t: number): RGB => [0, 1, 2].map((i) => a[i] + (b[i] - a[i]) * t) as RGB

/** 10 tonalità: 0-5 verso il bianco, 6 = colore base, 7-9 verso il blu notte. */
function scale(base: string): MantineColorsTuple {
  const c = hex(base)
  const white: RGB = [255, 255, 255]
  const deep: RGB = hex('#0f1d36')
  const light = [0.93, 0.84, 0.7, 0.52, 0.3, 0.12].map((t) => toHex(mix(c, white, t)))
  const dark = [0.14, 0.3, 0.48].map((t) => toHex(mix(c, deep, t)))
  return [...light, base, ...dark] as unknown as MantineColorsTuple
}

export const theme = createTheme({
  primaryColor: 'grace',
  primaryShade: 6,
  colors: { grace: scale(brand.blue), teal: scale(brand.teal), navy: scale(brand.navy) },
  fontFamily:
    'Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
  headings: { fontFamily: '"Outfit", Inter, system-ui, sans-serif', fontWeight: '600' },
  defaultRadius: 'md',
  components: {
    Title: { styles: { root: { color: brand.navy } } },
  },
})
