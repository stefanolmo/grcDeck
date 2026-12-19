"""Confronto tra due testi estratti, per paragrafo (riga)."""

from __future__ import annotations

import difflib


def compare_texts(a: str, b: str) -> list[dict]:
    """Blocchi ``{"op": equal|insert|delete|replace, "a": [righe], "b": [righe]}`` nell'ordine del testo."""
    la, lb = a.splitlines(), b.splitlines()
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=la, b=lb, autojunk=False).get_opcodes():
        out.append({"op": op, "a": la[i1:i2], "b": lb[j1:j2]})
    return out


def summary(blocks: list[dict]) -> dict:
    return {
        "added": sum(len(x["b"]) for x in blocks if x["op"] in ("insert", "replace")),
        "removed": sum(len(x["a"]) for x in blocks if x["op"] in ("delete", "replace")),
        "unchanged": sum(len(x["a"]) for x in blocks if x["op"] == "equal"),
    }
