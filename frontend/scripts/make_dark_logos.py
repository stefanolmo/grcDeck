"""Genera le varianti per tema scuro dei loghi GRaCe a partire dai PNG chiari in public/brand.

- il wordmark e il payoff (navy) diventano chiari, mantenendo la trasparenza originale;
- i toni scuri dello scudo vengono schiariti verso un blu chiaro, per non perdersi su fondo scuro.
Il disegno non viene alterato: cambiano solo i colori. Uso:  python3 scripts/make_dark_logos.py
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

BRAND = Path(__file__).resolve().parent.parent / "public" / "brand"
INK = np.array([232, 238, 250], dtype=float)  # #e8eefa: testo su sfondo scuro
LIFT_TO = np.array([120, 165, 255], dtype=float)  # blu chiaro: si schiarisce senza perdere saturazione


def lum(rgb):
    return (0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]) / 255


def lift_shield(rgb, floor=0.34, strength=0.62):
    """Schiarisce i pixel sotto 'floor' di luminanza verso un blu chiaro (più scuri = più schiariti)."""
    y = lum(rgb)
    t = np.clip((floor - y) / floor, 0, 1)[..., None] * strength
    return rgb + (LIFT_TO - rgb) * t


def text_start_column(alpha):
    """Prima colonna del wordmark: dopo il primo vuoto verticale ampio che segue lo scudo."""
    cols = (alpha > 20).any(axis=0)
    xs = np.where(cols)[0]
    x = xs.min()
    while x < len(cols) and cols[x]:
        x += 1  # attraversa lo scudo
    while x < len(cols) and not cols[x]:
        x += 1  # attraversa il vuoto
    return x


def build(src, dst, recolor_text):
    im = np.array(Image.open(src).convert("RGBA")).astype(float)
    rgb, a = im[..., :3], im[..., 3]
    out = lift_shield(rgb)
    if recolor_text:
        x0 = text_start_column(a)
        out[:, x0:, :] = INK  # solo colore: l'alpha originale disegna le lettere
    result = np.dstack([np.clip(out, 0, 255), a]).astype(np.uint8)
    Image.fromarray(result, "RGBA").save(dst, optimize=True)
    print(f"{dst.name}: ok")


if __name__ == "__main__":
    build(BRAND / "grace-logo-900.png", BRAND / "grace-logo-900-dark.png", recolor_text=True)
    build(BRAND / "grace-mark-128.png", BRAND / "grace-mark-128-dark.png", recolor_text=False)
    sys.exit(0)
