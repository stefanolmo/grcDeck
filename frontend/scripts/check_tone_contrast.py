"""Verifica il contrasto dei colori di stato (src/global.css) nei due temi.

Testo (fg su bg) ≥ 4,5:1 e pallino (dot su bg) ≥ 3:1 (componenti grafici, WCAG 1.4.11). Esce con errore se manca.
Uso:  python3 scripts/check_tone_contrast.py
"""
import re
import sys
from pathlib import Path

css = (Path(__file__).resolve().parent.parent / "src" / "global.css").read_text()


def lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def ratio(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def tokens(block):
    return {m.group(1): m.group(2) for m in re.finditer(r"--tone-([a-z]+-(?:fg|bg|dot)):\s*(#[0-9a-fA-F]{6})", block)}


section = css[css.index("Colori di stato"):]
light = tokens(re.search(r":root\s*\{(.*?)\}", section, re.S).group(1))
dark = tokens(re.search(r":root\[data-mantine-color-scheme='dark'\]\s*\{(.*?)\}", section, re.S).group(1))
bad = 0
for name, t in (("chiaro", light), ("scuro", dark)):
    for tone in sorted({k.rsplit("-", 1)[0] for k in t}):
        fg, bg, dot = t[f"{tone}-fg"], t[f"{tone}-bg"], t[f"{tone}-dot"]
        r_text, r_dot = ratio(fg, bg), ratio(dot, bg)
        ok = r_text >= 4.5 and r_dot >= 3
        bad += not ok
        print(f"{name:6} {tone:9} testo {r_text:4.1f}:1  pallino {r_dot:4.1f}:1  {'ok' if ok else 'DA CORREGGERE'}")
sys.exit(1 if bad else 0)
